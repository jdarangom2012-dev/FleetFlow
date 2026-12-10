"""Autenticación de la app móvil (ADR-005): access 15 min + refresh rotativo con detección de reuso."""

from django.contrib.auth import authenticate
from django.core import signing
from django_otp.plugins.otp_totp.models import TOTPDevice
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, serializers, status
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts import services as account_services
from apps.accounts.backends import canonical
from apps.accounts.models import MembershipRole, User, mfa_required_for
from apps.audit import services as audit
from apps.audit.models import Category, Scope
from apps.core import context, ratelimit
from apps.core.errors import BusinessError, problem_response

MFA_SALT = "fleetflow.api.mfa"
MFA_MAX_AGE = 300
TEMP_SALT = "fleetflow.api.temp-password"
TEMP_MAX_AGE = 900


class PublicAuthView(APIView):
    """Vistas sin autenticación previa: responden 401 (no 403) ante credenciales inválidas."""

    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def get_authenticate_header(self, request):
        return 'Bearer realm="api"'


class LoginThrottle(AnonRateThrottle):
    scope = "login"


class LoginSerializer(serializers.Serializer):
    email = serializers.CharField(max_length=254, help_text="Usuario o correo.")
    password = serializers.CharField(trim_whitespace=False, write_only=True)
    device_id = serializers.UUIDField(required=False)


class MfaSerializer(serializers.Serializer):
    mfa_token = serializers.CharField()
    code = serializers.RegexField(r"^\d{6}$")


class RefreshSerializer(serializers.Serializer):
    refresh = serializers.CharField()


def _tokens(user):
    refresh = RefreshToken.for_user(user)
    return {"access": str(refresh.access_token), "refresh": str(refresh), "token_type": "Bearer", "expires_in": 900}


INVALID_TITLE = "Usuario, correo, contraseña o código no válidos."


def _invalid(request):
    return problem_response(request, 401, "invalid_credentials", INVALID_TITLE)


def _needs_mfa(user) -> bool:
    with context.db_context(user_id=user.pk):
        roles = set(
            MembershipRole.all_objects.filter(membership__user_id=user.pk, membership__status="ACTIVA").values_list("role", flat=True)
        )
    return mfa_required_for(roles)


class LoginView(PublicAuthView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [LoginThrottle]

    @extend_schema(request=LoginSerializer, summary="Inicio de sesión (requiere red la primera vez)")
    def post(self, request):
        ser = LoginSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        email = canonical(ser.validated_data["email"])
        ip = ratelimit.client_ip(request)
        if ratelimit.is_locked("api", email, ip):
            raise BusinessError(status_code=429, code="too_many_attempts", title="Demasiados intentos. Espera 15 minutos.")
        user = authenticate(request, username=email, password=ser.validated_data["password"])
        if user is None or user.is_staff or not user.is_active:
            ratelimit.register_failure("api", email, ip)
            return _invalid(request)
        ratelimit.reset("api", email, ip)
        if user.must_change_password:
            # La app pide la contraseña nueva ahí mismo (conductores sin correo, 2026-12-04); el panel web sigue sirviendo.
            return problem_response(
                request,
                403,
                "password_change_required",
                # Las versiones anteriores de la app solo muestran este texto: debe decir dónde cambiarla.
                f"Tu contraseña es temporal. Créala en el navegador del celular: {request.build_absolute_uri('/app/')} "
                "y vuelve a ingresar aquí con la nueva.",
                change_token=signing.dumps({"uid": str(user.pk), "ph": _password_fingerprint(user)}, salt=TEMP_SALT),
            )
        return _finish_login(request, user)


def _password_fingerprint(user) -> str:
    """Liga el permiso de cambio a la contraseña temporal vigente: si cambia, el permiso deja de servir."""
    import hashlib

    return hashlib.sha256(user.password.encode()).hexdigest()[:16]


def _finish_login(request, user):
    has_device = TOTPDevice.objects.filter(user=user, confirmed=True).exists()
    if has_device:
        token = signing.dumps({"uid": str(user.pk)}, salt=MFA_SALT)
        return Response({"mfa_required": True, "mfa_token": token})
    if _needs_mfa(user):
        # Sin lanzar excepción: si viene de cambiar la contraseña temporal, el cambio no debe revertirse.
        return problem_response(
            request, 403, "mfa_setup_required", "Tu rol requiere verificación en dos pasos. Configúrala primero en el panel web."
        )
    audit.record(category=Category.AUTH, action="Inicio de sesión (app)", request=request, actor=user, scope=Scope.TENANT)
    return Response(_tokens(user))


class TemporaryPasswordSerializer(serializers.Serializer):
    change_token = serializers.CharField()
    new_password = serializers.CharField(trim_whitespace=False, write_only=True)


class TemporaryPasswordView(PublicAuthView):
    """Primer ingreso con contraseña temporal: la persona crea la suya desde la app y queda dentro."""

    throttle_classes = [LoginThrottle]

    @extend_schema(request=TemporaryPasswordSerializer, summary="Cambiar la contraseña temporal en el primer ingreso")
    def post(self, request):
        from django.core.exceptions import ValidationError

        from apps.accounts import passwords

        ser = TemporaryPasswordSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            data = signing.loads(ser.validated_data["change_token"], salt=TEMP_SALT, max_age=TEMP_MAX_AGE)
        except signing.BadSignature:
            return problem_response(request, 401, "change_token_invalid", "El permiso venció. Ingresa de nuevo con la contraseña temporal.")
        user = User.objects.filter(pk=data.get("uid"), is_active=True, is_staff=False).first()
        if user is None or not user.must_change_password or data.get("ph") != _password_fingerprint(user):
            return problem_response(request, 401, "change_token_invalid", "El permiso venció. Ingresa de nuevo con la contraseña temporal.")
        try:
            passwords.change(user, ser.validated_data["new_password"], request=request)
        except ValidationError as exc:
            return problem_response(request, 400, "password_rejected", " ".join(exc.messages))
        return _finish_login(request, user)


class MfaVerifyView(PublicAuthView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [LoginThrottle]

    @extend_schema(request=MfaSerializer, summary="Segundo paso: código TOTP")
    def post(self, request):
        ser = MfaSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            data = signing.loads(ser.validated_data["mfa_token"], salt=MFA_SALT, max_age=MFA_MAX_AGE)
        except signing.BadSignature:
            return _invalid(request)
        user = User.objects.filter(pk=data["uid"], is_active=True, is_staff=False).first()
        if user is None:
            return _invalid(request)
        ip = ratelimit.client_ip(request)
        if ratelimit.is_locked("api-mfa", str(user.pk), ip):
            raise BusinessError(status_code=429, code="too_many_attempts", title="Demasiados intentos. Espera 15 minutos.")
        for device in TOTPDevice.objects.filter(user=user, confirmed=True):
            if device.verify_token(ser.validated_data["code"]):
                ratelimit.reset("api-mfa", str(user.pk), ip)
                audit.record(
                    category=Category.AUTH, action="Inicio de sesión con MFA (app)", request=request, actor=user, scope=Scope.TENANT
                )
                return Response(_tokens(user))
        ratelimit.register_failure("api-mfa", str(user.pk), ip)
        audit.record(category=Category.AUTH, action="Código MFA incorrecto (app)", request=request, actor=user, scope=Scope.TENANT)
        return _invalid(request)


class RefreshView(PublicAuthView):
    """Rotación: cada refresh se usa una sola vez. Reusar uno ya rotado revoca todas las sesiones del usuario."""

    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    @extend_schema(request=RefreshSerializer, summary="Renovar el token de acceso")
    def post(self, request):
        ser = RefreshSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        raw = ser.validated_data["refresh"]
        try:
            refresh = RefreshToken(raw)
        except TokenError:
            self._handle_reuse(raw, request)
            return problem_response(request, 401, "token_not_valid", "La sesión expiró. Inicia sesión de nuevo.")
        user = User.objects.filter(pk=refresh.payload.get("sub"), is_active=True, is_staff=False).first()
        if user is None:
            return problem_response(request, 401, "token_not_valid", "La sesión expiró. Inicia sesión de nuevo.")
        refresh.blacklist()
        new = RefreshToken.for_user(user)
        return Response({"access": str(new.access_token), "refresh": str(new), "token_type": "Bearer", "expires_in": 900})

    @staticmethod
    def _handle_reuse(raw, request):
        """Si el token es auténtico pero ya fue rotado, se asume robo: se revocan todas las sesiones."""
        try:
            outstanding = OutstandingToken.objects.select_related("user").get(token=raw)
        except OutstandingToken.DoesNotExist:
            return
        if not BlacklistedToken.objects.filter(token=outstanding).exists() or outstanding.user is None:
            return
        for tok in OutstandingToken.objects.filter(user=outstanding.user):
            BlacklistedToken.objects.get_or_create(token=tok)
        audit.record(
            category=Category.AUTH,
            action="Reuso de token detectado: sesiones revocadas",
            request=request,
            actor=outstanding.user,
            scope=Scope.TENANT,
        )


class LogoutView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(request=RefreshSerializer, summary="Cerrar sesión (revoca el refresh)")
    def post(self, request):
        ser = RefreshSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            token = RefreshToken(ser.validated_data["refresh"])
            if str(token.payload.get("sub")) == str(request.user.pk):
                token.blacklist()
        except TokenError:
            pass
        return Response(status=status.HTTP_204_NO_CONTENT)


class AcceptInvitationSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    password = serializers.CharField(trim_whitespace=False, write_only=True, required=False)


class InvitationView(PublicAuthView):
    """Única vía de alta de usuarios (no hay registro público)."""

    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [LoginThrottle]

    @extend_schema(summary="Ver una invitación")
    def get(self, request, token):
        inv = account_services.find_invitation(token)
        if inv is None or not inv.is_usable:
            raise BusinessError(status_code=410, code="invitation_invalid", title="El enlace no es válido o ya venció.")
        return Response({"email": inv.email, "roles": inv.roles, "expires_at": inv.expires_at})

    @extend_schema(request=AcceptInvitationSerializer, summary="Aceptar invitación")
    def post(self, request, token):
        ser = AcceptInvitationSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            user = account_services.accept_invitation(
                raw_token=token,
                password=ser.validated_data.get("password"),
                full_name=ser.validated_data.get("full_name", ""),
                request=request,
            )
        except account_services.InvitationError as exc:
            raise BusinessError(status_code=410, code="invitation_invalid", title=str(exc)) from None
        except Exception as exc:  # validación de contraseña
            from django.core.exceptions import ValidationError

            if isinstance(exc, ValidationError):
                raise serializers.ValidationError({"password": exc.messages}) from None
            raise
        return Response({"email": user.email, "detail": "Cuenta activada. Ya puedes iniciar sesión."})
