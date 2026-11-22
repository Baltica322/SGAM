# Pruebas de SGAM

**Fecha:** 22 de noviembre de 2026  
**Entorno:** Windows, Django 5.2.19 y SQLite en memoria. Las pruebas usaron sus propios datos.  
**Resultado:** 34 de 34 pruebas automatizadas aprobadas en 2,767 segundos. También pasaron tres comprobaciones adicionales del formulario.

## Ajuste en Tipos de servicio

El formulario de creación y edición separa la casilla de disponibilidad del grupo de compatibilidad. Las casillas de maquinaria tienen más espacio, se pueden activar pulsando su etiqueta y se distribuyen en columnas según el espacio disponible. Se retiró de la plantilla el bloque vacío de unidad de cobro, porque ese campo no pertenece al formulario de tipos de servicio.

## Cobertura de la suite

| Área | Casos comprobados | Resultado |
| --- | --- | --- |
| Tipos de servicio y accesos | Gestión por usuarios autorizados, configuración de compatibilidad, tipos inactivos y conservación del historial | Aprobado |
| Maquinaria y mantenciones | Registro y edición, ficha, fotos, historial, validación de costos y fechas | Aprobado |
| Arriendos y calendario | Registro y edición, rechazo de horarios superpuestos, selección de equipos compatibles y datos del evento | Aprobado |
| Tarifas y cálculo | Cobro por hora o hectárea, cantidades inválidas, ausencia de tarifa y conservación de la tarifa histórica | Aprobado |
| Cobranza | Abonos, reintentos, pago completo, deudas vencidas y restricciones sobre arriendos con abonos | Aprobado |
| Reportes y panel | Exportaciones CSV y PDF, filtros, paginación y comparación de actividad semanal y mensual | Aprobado |

## Comprobaciones adicionales

| Comprobación | Resultado |
| --- | --- |
| Catálogo de maquinaria vacío | Se mostró el enlace para registrar tipos de maquinaria. |
| Alta y reapertura del formulario de edición | Se renderizaron cuatro casillas con identificadores únicos y se conservaron la disponibilidad y los dos equipos seleccionados. |
| Formulario enviado sin nombre | Se mostró el error y se mantuvieron las casillas seleccionadas. |
| Sintaxis de JavaScript | Pasaron los cuatro archivos de la carpeta de recursos estáticos. |
| Migraciones de Django | Las migraciones existentes se aplicaron en la base de prueba y la revisión no detectó cambios pendientes. |
| Revisión del diff | Pasó sin errores de espacios en blanco. |

## Alcance

La prueba en Chrome headless no devolvió un resultado verificable. Queda pendiente comprobar visualmente el formulario, el calendario y Control de pagos en distintos anchos. La ejecución cubrió SQLite. Las pruebas en MariaDB y las pruebas de carga quedan pendientes.

## Cómo repetir la suite

Desde la carpeta SGAM en PowerShell:

```powershell
$env:USE_SQLITE = 'True'
.\.venv\Scripts\python.exe manage.py test -v 2
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
```
