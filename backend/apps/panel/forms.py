from django import forms

from apps.accounts.models import Role
from apps.tenancy.models import TenantSettings

INPUT = "ff-input"


class LoginForm(forms.Form):
    email = forms.CharField(
        label="Usuario o correo",
        max_length=254,
        help_text="Tu usuario, o el correo con el que te invitaron.",
        widget=forms.TextInput(attrs={"autocomplete": "username", "autocapitalize": "none", "class": INPUT, "autofocus": True}),
    )
    password = forms.CharField(
        label="Contraseña",
        help_text="Los errores no indican si el correo existe. Cinco intentos fallidos bloquean el acceso 15 minutos.",
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password", "class": INPUT}),
    )


class OtpForm(forms.Form):
    code = forms.RegexField(
        regex=r"^\d{6}$",
        label="Código de verificación",
        help_text="Código de 6 dígitos de tu app autenticadora.",
        error_messages={"invalid": "Escribe los 6 dígitos."},
        widget=forms.TextInput(
            attrs={"inputmode": "numeric", "autocomplete": "one-time-code", "class": INPUT, "maxlength": 6, "autofocus": True}
        ),
    )


class AcceptInvitationForm(forms.Form):
    full_name = forms.CharField(
        label="Nombre completo",
        max_length=150,
        help_text="Como quieres que te vean tus compañeros.",
        widget=forms.TextInput(attrs={"class": INPUT}),
    )
    password = forms.CharField(
        label="Contraseña",
        help_text="Mínimo 12 caracteres; evita datos personales y contraseñas comunes.",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "class": INPUT}),
    )
    password2 = forms.CharField(
        label="Repite la contraseña",
        help_text="Debe coincidir con la anterior.",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "class": INPUT}),
    )

    def clean(self):
        data = super().clean()
        if data.get("password") and data.get("password") != data.get("password2"):
            self.add_error("password2", "Las contraseñas no coinciden.")
        return data


class ForgotPasswordForm(forms.Form):
    email = forms.EmailField(
        label="Correo",
        help_text="Si la cuenta existe, recibirá un enlace válido por una hora.",
        widget=forms.EmailInput(attrs={"autocomplete": "username", "class": INPUT, "autofocus": True}),
    )


class NewPasswordForm(forms.Form):
    password = forms.CharField(
        label="Contraseña nueva",
        help_text="Mínimo 12 caracteres; evita datos personales y contraseñas comunes.",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "class": INPUT}),
    )
    password2 = forms.CharField(
        label="Repite la contraseña nueva",
        help_text="Debe coincidir con la anterior.",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "class": INPUT}),
    )

    def clean(self):
        data = super().clean()
        if data.get("password") and data.get("password") != data.get("password2"):
            self.add_error("password2", "Las contraseñas no coinciden.")
        return data


class ChangePasswordForm(NewPasswordForm):
    current = forms.CharField(
        label="Contraseña actual",
        help_text="Para confirmar que eres tú.",
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password", "class": INPUT}),
    )
    field_order = ["current", "password", "password2"]


class DisableMfaForm(forms.Form):
    current = forms.CharField(
        label="Contraseña actual",
        help_text="Para confirmar que eres tú.",
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password", "class": INPUT}),
    )
    code = forms.RegexField(
        regex=r"^\d{6}$",
        label="Código de verificación",
        help_text="Código de 6 dígitos de tu app autenticadora.",
        error_messages={"invalid": "Escribe los 6 dígitos."},
        widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "one-time-code", "class": INPUT, "maxlength": 6}),
    )


class InviteForm(forms.Form):
    email = forms.EmailField(
        label="Correo",
        help_text="Recibirá un enlace de un solo uso que expira en 72 horas.",
        widget=forms.EmailInput(attrs={"class": INPUT}),
    )
    roles = forms.MultipleChoiceField(
        label="Roles",
        choices=Role.choices,
        help_text="Una persona puede tener varios roles: recibe la suma de permisos, pero nunca aprueba sus propios gastos.",
        widget=forms.CheckboxSelectMultiple,
    )

    def __init__(self, *args, allowed_roles=None, **kwargs):
        super().__init__(*args, **kwargs)
        if allowed_roles is not None:
            self.fields["roles"].choices = [c for c in Role.choices if c[0] in allowed_roles]


class CreateMemberForm(forms.Form):
    """Alta directa sin correo: la forma principal para conductores (Juan, 2026-12-04)."""

    full_name = forms.CharField(
        label="Nombre completo",
        max_length=150,
        help_text="Como aparece en su documento. Ejemplo: Carlos Andrés Ríos.",
        widget=forms.TextInput(attrs={"class": INPUT, "autocomplete": "off"}),
    )
    roles = forms.MultipleChoiceField(
        label="Roles",
        choices=Role.choices,
        initial=[Role.DRIVER],
        help_text="Conductor: usa la app del celular. Una persona puede tener varios roles.",
        widget=forms.CheckboxSelectMultiple,
    )
    phone = forms.CharField(
        label="Celular",
        max_length=20,
        required=False,
        help_text="Para enviarle los datos de acceso por WhatsApp. Ejemplo: 300 123 4567.",
        widget=forms.TextInput(attrs={"class": INPUT, "inputmode": "tel", "autocomplete": "off"}),
    )
    username = forms.CharField(
        label="Usuario",
        max_length=30,
        required=False,
        help_text="Con este nombre ingresa a la app. Si lo dejas vacío lo creamos del nombre, por ejemplo carlos.rios.",
        widget=forms.TextInput(attrs={"class": INPUT, "autocomplete": "off", "autocapitalize": "none"}),
    )
    email = forms.EmailField(
        label="Correo (opcional)",
        required=False,
        help_text="Solo si tiene. Sirve para recuperar la contraseña por su cuenta.",
        widget=forms.EmailInput(attrs={"class": INPUT, "autocomplete": "off"}),
    )
    document_last4 = forms.RegexField(
        label="Últimos 4 dígitos del documento (opcional)",
        regex=r"^\d{4}$",
        required=False,
        help_text="Solo los últimos 4: FleetFlow no guarda el documento completo.",
        error_messages={"invalid": "Escribe exactamente 4 dígitos."},
        widget=forms.TextInput(attrs={"class": INPUT, "inputmode": "numeric", "maxlength": 4, "autocomplete": "off"}),
    )
    driver = forms.ChoiceField(
        label="¿Ya está en Conductores?",
        required=False,
        help_text="Si ya lo registraste en Conductores sin cuenta, elígelo para no duplicarlo.",
        widget=forms.Select(attrs={"class": INPUT}),
    )

    def __init__(self, *args, allowed_roles=None, driver_choices=(), **kwargs):
        super().__init__(*args, **kwargs)
        if allowed_roles is not None:
            self.fields["roles"].choices = [c for c in Role.choices if c[0] in allowed_roles]
        self.fields["driver"].choices = [("", "No, es nuevo"), *driver_choices]
        if not driver_choices:
            del self.fields["driver"]

    def clean_username(self):
        return (self.cleaned_data.get("username") or "").strip().lower()

    def clean(self):
        data = super().clean()
        if data.get("driver") and "DRIVER" not in (data.get("roles") or []):
            self.add_error("driver", "Para vincularlo a Conductores, marca el rol Conductor.")
        return data


class EditMemberForm(forms.Form):
    """Editar una persona de la empresa (Juan, 16-dic-2026). Nombre, usuario y correo solo si la cuenta es exclusiva."""

    full_name = forms.CharField(label="Nombre completo", max_length=150, widget=forms.TextInput(attrs={"class": INPUT}))
    username = forms.CharField(
        label="Usuario",
        max_length=30,
        required=False,
        help_text="Con este nombre ingresa a la app. Letras minúsculas, números, punto o guion.",
        widget=forms.TextInput(attrs={"class": INPUT, "autocapitalize": "none", "autocomplete": "off"}),
    )
    email = forms.EmailField(label="Correo (opcional)", required=False, widget=forms.EmailInput(attrs={"class": INPUT}))
    roles = forms.MultipleChoiceField(
        label="Roles", choices=Role.choices, help_text="Una persona puede tener varios roles.", widget=forms.CheckboxSelectMultiple
    )
    status = forms.ChoiceField(
        label="Estado",
        choices=[("ACTIVA", "Activa"), ("SUSPENDIDA", "Suspendida")],
        help_text="Suspendida: no puede ingresar, pero conserva su cuenta y su historial.",
        widget=forms.Select(attrs={"class": INPUT}),
    )

    def __init__(self, *args, allowed_roles=(), identity=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["roles"].choices = [c for c in Role.choices if c[0] in allowed_roles]
        if not identity:
            for f in ("full_name", "username", "email"):
                del self.fields[f]

    def clean_username(self):
        return (self.cleaned_data.get("username") or "").strip().lower()


class ChangeRequestForm(forms.Form):
    message = forms.CharField(
        label="¿Qué necesitas?",
        max_length=500,
        help_text="Ejemplo: ampliar a 30 vehículos desde el próximo mes. NautilusTech revisa y aplica el cambio.",
        widget=forms.Textarea(attrs={"rows": 3, "class": INPUT}),
    )


class SupportGrantForm(forms.Form):
    staff_email = forms.EmailField(
        label="Correo del soporte de NautilusTech",
        help_text="Persona de soporte que podrá ver (solo lectura) la información de tu empresa.",
        widget=forms.EmailInput(attrs={"class": INPUT}),
    )
    hours = forms.IntegerField(
        label="Duración (horas)",
        min_value=1,
        max_value=72,
        initial=24,
        help_text="Al vencer, el acceso termina automáticamente. Máximo 72 horas.",
        widget=forms.NumberInput(attrs={"class": INPUT}),
    )
    reason = forms.CharField(
        label="Motivo",
        max_length=300,
        help_text="Queda en la auditoría. Ejemplo: revisar un error de sincronización.",
        widget=forms.TextInput(attrs={"class": INPUT}),
    )


class TenantSettingsForm(forms.ModelForm):
    alert_days = forms.CharField(
        label="Días de aviso de documentos",
        help_text="Separados por coma, de 1 a 365. Ejemplo: 30, 15, 7.",
        max_length=40,
        widget=forms.TextInput(attrs={"class": INPUT}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["alert_days"].initial = ", ".join(str(d) for d in self.instance.doc_alert_days or [])

    def clean_alert_days(self):
        try:
            days = sorted({int(x) for x in self.cleaned_data["alert_days"].split(",") if x.strip()}, reverse=True)
        except ValueError:
            days = []
        if not days or len(days) > 6 or days[-1] < 1 or days[0] > 365:
            raise forms.ValidationError("Escribe hasta seis números de 1 a 365, separados por coma.")
        return days

    def save(self, commit=True):
        self.instance.doc_alert_days = self.cleaned_data["alert_days"]
        return super().save(commit)

    class Meta:
        model = TenantSettings
        fields = [
            "gps_moving_seconds",
            "gps_stopped_seconds",
            "offline_login_hours",
            "double_control",
            "finance_margin_for_admin",
            "cost_allocation_method",
            "speed_limit_kmh",
            "gps_retention_days",
            "emergency_name",
            "emergency_phone",
        ]
        help_texts = {
            "emergency_name": "Quién atiende. Ejemplo: Coordinación 24 horas.",
            "emergency_phone": "La app muestra un botón para llamar. No garantiza despacho ni reemplaza la línea 123.",
            "gps_moving_seconds": "Cada cuánto se guarda la posición con el vehículo en movimiento. Propuesta: 30 s.",
            "gps_stopped_seconds": "Cada cuánto se guarda la posición con el vehículo detenido. Propuesta: 120 s.",
            "offline_login_hours": "Horas que alguien puede entrar sin conexión tras su último inicio en línea. Propuesta: 72 h.",
            "double_control": "Si está activo, quien registró o aprobó todos los gastos no puede cerrar sola la liquidación.",
            "speed_limit_kmh": "Aviso informativo si se supera de forma sostenida. Vacío: sin aviso general.",
            "gps_retention_days": "Días que se guarda el recorrido detallado. Después se borra. Propuesta: 90.",
            "cost_allocation_method": "Cómo se reparten entre los viajes los gastos del vehículo que no son de un servicio.",
            "finance_margin_for_admin": "Permite que el Administrador vea el margen y el dashboard financiero.",
        }
        widgets = {
            f: forms.NumberInput(attrs={"class": INPUT})
            for f in ["gps_moving_seconds", "gps_stopped_seconds", "offline_login_hours", "speed_limit_kmh", "gps_retention_days"]
        }
        widgets |= {f: forms.TextInput(attrs={"class": INPUT}) for f in ["emergency_name", "emergency_phone"]}
