# FleetFlow AI — contrato de desarrollo

Ruta Windows: D:\\Obras\\FleetFlow. Producto NautilusTech. Leer README y todos los documentos docs/ antes de modificar código. No asumir que existe infraestructura ni credenciales. Inspeccionar repositorio, versiones y entorno; no sobrescribir trabajo existente. Implementar un sprint a la vez, presentar plan y esperar aprobación antes de iniciar el siguiente. Registrar ADR, migraciones, pruebas y evidencia. No declarar funcionalidades terminadas sin pruebas. No usar datos reales en fixtures. No hacer push ni desplegar sin autorización. Nunca almacenar secretos en Git. Ante contradicción, seguridad y aislamiento de empresas prevalecen; solicitar decisión. Los precios, nombre, proveedores y límites son propuestas pendientes de validación. Empezar exclusivamente por Sprint 00.



\### Requisitos obligatorios de multiempresa, administración y licenciamiento



FleetFlow AI será una plataforma SaaS multiempresa.



1\. Únicamente el superadministrador de NautilusTech podrá crear empresas, asignar planes, establecer la cantidad máxima de vehículos contratados, modificar licencias y activar o suspender suscripciones.

2\. La superadministración se implementará mediante Django Admin con django-jazzmin, personalizado con la identidad visual de FleetFlow AI.

3\. Los administradores empresariales utilizarán un panel independiente desarrollado con Django, TailwindCSS y HTMX. No tendrán acceso al Django Admin de NautilusTech.

4\. Cada empresa tendrá aislamiento estricto de información, usuarios, vehículos, conductores, servicios, gastos, archivos y posiciones GPS.

5\. El administrador empresarial podrá registrar vehículos únicamente hasta el límite autorizado por el superadministrador.

6\. La validación de licencias deberá realizarse en el backend de manera transaccional, evitando superar el límite mediante solicitudes concurrentes o sincronización offline.

7\. Los módulos disponibles dependerán del plan contratado.

8\. No se permitirá el registro público autónomo de empresas.

9\. Se implementará auditoría de cambios de licencias, suscripciones, permisos y accesos administrativos.

10\. La suspensión de una suscripción no eliminará la información histórica ni los registros pendientes de sincronización.

11\. Se implementarán pruebas automatizadas de aislamiento multiempresa, permisos, licenciamiento y seguridad.

12\. Actualizar toda la documentación, el modelo de datos, los contratos API, el manual de usuario y los criterios de aceptación para incorporar estos requisitos.

13\. Incluir las pantallas de superadministración en el manual ilustrado, con sus respectivas ayudas contextuales y tooltips.



Estos requisitos son obligatorios desde el Sprint 00.



\## Stack tecnológico obligatorio



\- Backend: Python, Django y Django REST Framework.

\- Superadministración: Django Admin + django-jazzmin.

\- Frontend empresarial: Django Templates, HTML5, Tailwind CSS y HTMX.

\- Aplicación móvil: React Native, Expo y TypeScript.

\- Base de datos en la nube: PostgreSQL + PostGIS.

\- Base de datos móvil: SQLite.

\- Arquitectura offline-first: Transactional Outbox, sincronización bidireccional automática e idempotencia.

\- Conectividad: NetInfo.

\- GPS: Expo Location y Expo TaskManager.

\- Mapas: MapLibre.

\- Comunicación en tiempo real: Django Channels y WebSockets.

\- Procesamiento asíncrono: Celery y Redis.

\- Seguridad móvil: Expo SecureStore.

\- Inteligencia artificial: adaptadores independientes para STT, OCR y LLM.

\- Almacenamiento de archivos: Azure Blob Storage o compatible con S3.

\- Documentación API: OpenAPI.

\- Infraestructura: Linux, Docker Compose y Nginx.

\- Control de versiones: Git.

\- Pruebas backend: pytest y pytest-django.

\- Pruebas móviles: Jest y React Native Testing Library.

\- Pruebas web end-to-end: Playwright.



\### Restricciones obligatorias



1\. Utilizar una arquitectura de monolito modular.

2\. No implementar microservicios inicialmente.

3\. No sustituir las tecnologías seleccionadas sin autorización.

4\. Verificar las versiones estables y compatibles durante el Sprint 00.

5\. Fijar las versiones de todas las dependencias.

6\. Mantener ambientes independientes de desarrollo, pruebas y producción.

7\. Priorizar tecnologías de código abierto para reducir costos operativos.

8\. No contratar servicios externos de pago sin autorización.

9\. Documentar todas las decisiones arquitectónicas mediante ADR.

10\. Garantizar compatibilidad con Android e iOS.

11\. Mantener Tailwind CSS como tecnología principal de diseño web.

12\. Actualizar docs/02-arquitectura.md con todas estas definiciones.

## Modelo comercial y licenciamiento obligatorio

Antes de diseñar o implementar cualquier funcionalidad, consultar obligatoriamente:

`docs/06-modelo-comercial-licenciamiento.md`

Este documento establece el modelo comercial oficial de FleetFlow AI:

- Cobro mensual por vehículo.
- Plan Esencial: $15.000 COP.
- Plan Profesional: $30.000 COP.
- Plan Inteligente AI: $50.000 COP.
- Administración comercial exclusiva mediante Django Admin + Jazzmin.
- Licenciamiento y funcionalidades configurables.
- Arquitectura multiempresa.

Todos los sprints deberán respetar estas definiciones.

No modificar las condiciones comerciales aprobadas sin autorización expresa de NautilusTech.



