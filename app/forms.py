from decimal import Decimal

from django import forms
from django.utils.functional import cached_property
from django.utils import timezone
from .models import Servicio, ClientePredio, Maquinaria, EstadoMaquina, TipoMaquinaria, TipoServicio, Mantencion, UnidadCobro, EstadoServicio
from django.db.models import Q


class CrearArriendoForm(forms.ModelForm):
    unidad_cobro = forms.ChoiceField(
        label='Modalidad de cobro',
        choices=[('', 'Selecciona una modalidad'), *UnidadCobro.choices],
        widget=forms.Select(attrs={'class': 'form-control'}),
    )

    class Meta:
        model = Servicio

        fields = [
            'id_clientepredio',
            'tipo_servicio',
            'id_maquinaria',
            'unidad_cobro',
            'fecha_inicio',
            'fecha_termino',
            'h_trabajadas',
        ]

        labels = {
            'id_clientepredio': 'Cliente / Predio',
            'tipo_servicio': 'Tipo de servicio',
            'id_maquinaria': 'Maquinaria',
            'fecha_inicio': 'Fecha de inicio',
            'fecha_termino': 'Fecha de término (opcional)',
            'h_trabajadas': 'Cantidad de hectáreas',
        }

        widgets = {
            'tipo_servicio': forms.Select(attrs={'class': 'form-control'}),
            'id_clientepredio': forms.Select(attrs={
                'class': 'form-control',
                'id': 'id_clientepredio'
            }),

            'id_maquinaria': forms.Select(attrs={
                'class': 'form-control',
                'id': 'id_maquinaria'
            }),

            'fecha_inicio': forms.DateTimeInput(
                attrs={
                    'class': 'form-control',
                    'type': 'datetime-local'
                },
                format='%Y-%m-%dT%H:%M'
            ),

            'fecha_termino': forms.DateTimeInput(
                attrs={
                    'class': 'form-control',
                    'type': 'datetime-local'
                },
                format='%Y-%m-%dT%H:%M'
            ),

            'h_trabajadas': forms.NumberInput(attrs={
                'class': 'form-control',
                'id': 'id_h_trabajadas',
                'placeholder': 'Ej: 15.5',
                'min': '0.01',
                'step': '0.01'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.maquinaria_original_id = self.instance.id_maquinaria_id
        self.unidad_original = self.instance.unidad_cobro
        self.tarifa_original = self.instance.tarifa_aplicada
        if not self.instance.pk:
            self.initial['unidad_cobro'] = ''
        self.unidad_seleccionada = self['unidad_cobro'].value()
        self.fields['h_trabajadas'].label = (
            'Cantidad de horas' if self.unidad_seleccionada == UnidadCobro.HORA
            else 'Cantidad de hectáreas'
        )
        tipos_permitidos = Q(activo=True)
        tipo_actual = self.instance.tipo_servicio_id
        if self.instance.pk and tipo_actual:
            tipos_permitidos |= Q(pk=tipo_actual)

        campo_tipo = self.fields['tipo_servicio']
        campo_tipo.queryset = TipoServicio.objects.filter(tipos_permitidos)
        campo_tipo.required = not self.instance.pk or tipo_actual is not None
        self.sin_tipos_activos = not campo_tipo.queryset.exists()

        tipo_elegido = str(self['tipo_servicio'].value() or '')
        opciones = self.opciones_maquinaria.get(tipo_elegido, [])
        campo_maquinaria = self.fields['id_maquinaria']
        campo_maquinaria.queryset = Maquinaria.objects.filter(pk__in=[
            opcion['id'] for opcion in opciones
        ]).order_by('nombre_equipo', 'pk')
        campo_maquinaria.empty_label = 'Selecciona una maquinaria'
        campo_maquinaria.error_messages['invalid_choice'] = (
            'Selecciona una maquinaria habilitada y compatible con el servicio.'
        )

        clientes_qs = ClientePredio.objects.filter(activo=True)
        if self.instance and self.instance.pk and self.instance.id_clientepredio_id:
            clientes_qs = ClientePredio.objects.filter(
                Q(activo=True) | Q(pk=self.instance.id_clientepredio_id)
            )
        self.fields['id_clientepredio'].queryset = clientes_qs.order_by(
            'nombre', 'apellido'
        )

        self.fields['fecha_inicio'].input_formats = [
            '%Y-%m-%dT%H:%M'
        ]

        self.fields['fecha_termino'].input_formats = [
            '%Y-%m-%dT%H:%M'
        ]

        self.fields['fecha_termino'].required = False

    @cached_property
    def opciones_maquinaria(self):
        operativas = list(Maquinaria.objects.filter(
            maquina_activa=True, id_estadomaquina__nombre_estado__iexact='Operativa',
        ).order_by('nombre_equipo', 'pk').values(
            'id_maquinaria', 'nombre_equipo', 'id_tipomaquina_id', 'tarifa_hora',
        ))
        opciones = {}
        original = self.instance.id_maquinaria if self.instance.pk and self.instance.id_maquinaria_id else None
        tipo_original = str(self.instance.tipo_servicio_id or '')
        for tipo in self.fields['tipo_servicio'].queryset.prefetch_related('tipos_maquinaria'):
            clave = str(tipo.pk)
            tipos_permitidos = {maquinaria.pk for maquinaria in tipo.tipos_maquinaria.all()}
            opciones[clave] = [
                {'id': equipo['id_maquinaria'], 'nombre': equipo['nombre_equipo']}
                for equipo in operativas
                if equipo['id_tipomaquina_id'] in tipos_permitidos
            ]

        # Las asignaciones históricas pueden conservarse aunque el catálogo cambie.
        if original:
            disponibles = opciones.setdefault(tipo_original, [])
            if not any(opcion['id'] == original.pk for opcion in disponibles):
                disponibles.append({'id': original.pk, 'nombre': original.nombre_equipo})
        return opciones

    @property
    def tarifa_a_aplicar(self):
        maquinaria = self.cleaned_data['id_maquinaria']
        if (self.instance.pk and self.maquinaria_original_id == maquinaria.pk
                and self.unidad_original == self.unidad_seleccionada):
            return self.tarifa_original
        if self.unidad_seleccionada == UnidadCobro.HORA:
            return maquinaria.tarifa_hora
        return maquinaria.tarifa_hectarea

    def clean(self):
        cleaned_data = super().clean()

        inicio = cleaned_data.get('fecha_inicio')
        termino = cleaned_data.get('fecha_termino')
        hectareas = cleaned_data.get('h_trabajadas')
        maquinaria = cleaned_data.get('id_maquinaria')
        self.unidad_seleccionada = cleaned_data.get('unidad_cobro')

        # 1. Validar orden de las fechas.
        if inicio and termino and termino <= inicio:
            self.add_error(
                'fecha_termino',
                'La fecha de término debe ser posterior a la fecha de inicio.'
            )

        # 2. h_trabajadas almacena la cantidad en la modalidad elegida.
        if hectareas is None and 'h_trabajadas' not in self.errors:
            self.add_error('h_trabajadas', 'Ingresa la cantidad de horas o hectáreas.')
        elif hectareas is not None and hectareas <= 0:
            self.add_error(
                'h_trabajadas',
                'La cantidad debe ser mayor que cero.'
            )
        if maquinaria and self.unidad_seleccionada:
            tarifa = self.tarifa_a_aplicar
            if tarifa is None or tarifa <= 0 or tarifa > 2147483647:
                self.add_error('unidad_cobro', 'La maquinaria no tiene una tarifa disponible para esta modalidad.')

        # 3. Validar habilitación de la maquinaria.
        if maquinaria:
            es_maquina_original = (
                self.instance.pk
                and self.instance.id_maquinaria_id == maquinaria.pk
            )

            if not es_maquina_original:
                if not maquinaria.maquina_activa:
                    self.add_error(
                        'id_maquinaria',
                        'La maquinaria está deshabilitada.'
                    )

                elif maquinaria.id_estadomaquina.nombre_estado.lower() != 'operativa':
                    self.add_error(
                        'id_maquinaria',
                        'La maquinaria no se encuentra operativa.'
                    )

        # 4. Validar superposición de arriendos.
        if inicio and maquinaria and not self.errors:

            arriendos_existentes = Servicio.objects.filter(
                id_maquinaria=maquinaria
            ).exclude(
                id_estadoServicio__nombre_estado__iexact='Cancelado'
            )

            # Excluir el propio arriendo al editar.
            if self.instance.pk:
                arriendos_existentes = arriendos_existentes.exclude(
                    pk=self.instance.pk
                )

            # Dos períodos se superponen cuando:
            # inicio_existente < termino_nuevo
            # y termino_existente > inicio_nuevo.
            # Un término vacío se considera indefinido.

            if termino:
                arriendos_existentes = arriendos_existentes.filter(
                    fecha_inicio__lt=termino
                )

            arriendos_existentes = arriendos_existentes.filter(
                Q(fecha_termino__gt=inicio)
                | Q(fecha_termino__isnull=True)
            )

            if arriendos_existentes.exists():
                self.add_error(
                    'id_maquinaria',
                    forms.ValidationError(
                        'Esta maquinaria ya tiene un arriendo registrado que coincide con las fechas seleccionadas.',
                        code='reserva_superpuesta',
                    )
                )

        return cleaned_data

    def save(self, commit=True):
        arriendo = super().save(commit=False)
        arriendo.tarifa_aplicada = self.tarifa_a_aplicar
        if commit:
            arriendo.save()
            self.save_m2m()
        return arriendo


class CrearMaquinariaForm(forms.ModelForm):

    class Meta:
        model = Maquinaria

        fields = [
            'nombre_equipo',
            'patente',
            'id_tipomaquina',
            'id_estadomaquina',
            'tarifa_hectarea',
            'tarifa_hora',
            'maquina_activa',
            'foto',
        ]

        labels = {
            'nombre_equipo': 'Nombre del equipo',
            'patente': 'Patente',
            'id_tipomaquina': 'Tipo de maquinaria',
            'id_estadomaquina': 'Estado de la máquina',
            'tarifa_hectarea': 'Tarifa por hectárea',
            'tarifa_hora': 'Tarifa por hora (opcional)',
            'maquina_activa': 'Máquina activa',
            'foto': 'Foto del equipo (opcional)',
        }

        help_texts = {
            'tarifa_hectarea': 'Precio en pesos por cada hectárea.',
            'tarifa_hora': 'Precio en pesos por cada hora. En blanco, esta modalidad no estará disponible.',
        }

        widgets = {
            'nombre_equipo': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Ej: Tractor John Deere 6110'
            }),

            'patente': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Ej: AB-CD-12'
            }),

            'id_tipomaquina': forms.Select(attrs={
                'class': 'form-control'
            }),

            'id_estadomaquina': forms.Select(attrs={
                'class': 'form-control'
            }),

            'tarifa_hectarea': forms.NumberInput(attrs={
                'class': 'form-control',
                'placeholder': 'Ej: 45000',
                'min': '1',
                'step': '1'
            }),

            'tarifa_hora': forms.NumberInput(attrs={'class': 'form-control', 'min': '1', 'step': '1'}),
            'foto': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/jpeg,image/png,image/webp'}),
            'maquina_activa': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['id_tipomaquina'].queryset = (
            TipoMaquinaria.objects.all().order_by('nombre_tipo')
        )

        self.fields['id_estadomaquina'].queryset = (
            EstadoMaquina.objects.all().order_by('nombre_estado')
        )

        self.fields['patente'].required = False

    def clean_nombre_equipo(self):
        nombre = self.cleaned_data['nombre_equipo'].strip()

        if not nombre:
            raise forms.ValidationError(
                'Debes ingresar el nombre del equipo.'
            )

        return nombre

    def clean_foto(self):
        foto = self.cleaned_data.get('foto')
        if foto and hasattr(foto, 'image'):
            if foto.image.format not in {'JPEG', 'PNG', 'WEBP'}:
                raise forms.ValidationError('Sube una foto en formato JPEG, PNG o WebP.')
            if foto.size > 5 * 1024 * 1024:
                raise forms.ValidationError('La foto debe pesar como máximo 5 MB.')
        return foto

    def clean_tarifa_hectarea(self):
        tarifa = self.cleaned_data['tarifa_hectarea']

        if tarifa <= 0:
            raise forms.ValidationError('La tarifa debe ser mayor que cero.')
        if tarifa > 2147483647:
            raise forms.ValidationError('La tarifa no puede superar 2147483647 pesos.')

        return tarifa

    def clean_tarifa_hora(self):
        tarifa = self.cleaned_data.get('tarifa_hora')
        # tarifa_aplicada usa un INT con signo en los arriendos existentes.
        if tarifa is not None and tarifa > 2147483647:
            raise forms.ValidationError('La tarifa no puede superar 2147483647 pesos.')
        return tarifa

    def clean_patente(self):
        patente = self.cleaned_data.get('patente')

        if patente:
            patente = patente.strip().upper()

        return patente



class ClientePredioForm(forms.ModelForm):

    class Meta:
        model = ClientePredio

        fields = [
            'nombre',
            'apellido',
            'correo',
            'telefono',
            'direccion_predio'
        ]

        labels = {
            'nombre': 'Nombre',
            'apellido': 'Apellido',
            'correo': 'Correo electrónico',
            'telefono': 'Teléfono',
            'direccion_predio': 'Dirección del predio'
        }

        widgets = {
            'nombre': forms.TextInput(attrs={
                'placeholder': 'Ej: Juan',
                'autocomplete': 'given-name'
            }),
            'apellido': forms.TextInput(attrs={
                'placeholder': 'Ej: Pérez',
                'autocomplete': 'family-name'
            }),
            'correo': forms.EmailInput(attrs={
                'placeholder': 'Ej: cliente@correo.cl',
                'autocomplete': 'email'
            }),
            'telefono': forms.TextInput(attrs={
                'placeholder': 'Ej: +56912345678',
                'autocomplete': 'tel'
            }),
            'direccion_predio': forms.TextInput(attrs={
                'placeholder': 'Ej: Ruta U-400, km 12'
            })
        }

    def clean_correo(self):
        return self.cleaned_data['correo'].strip().lower()

    def clean_telefono(self):
        telefono = self.cleaned_data['telefono'].strip()

        if not telefono.lstrip('+').isdigit():
            raise forms.ValidationError(
                'Ingresa un teléfono válido, utilizando solo números y el signo + opcional.'
            )

        return telefono


class RegistrarAbonoForm(forms.Form):
    monto = forms.DecimalField(max_digits=18, decimal_places=2, min_value=Decimal('0.01'))
    referencia = forms.UUIDField(widget=forms.HiddenInput)


class FiltrosCobranzaForm(forms.Form):

    # ==========================================
    # BÚSQUEDA GENERAL
    # ==========================================

    buscar = forms.CharField(
        label='Búsqueda general',
        required=False,
        max_length=100,
        widget=forms.TextInput(attrs={
            'placeholder': 'Cliente, patente, predio...'
        })
    )

    # ==========================================
    # PERÍODO DEL REPORTE
    # ==========================================

    tipo_fecha = forms.ChoiceField(
        label='Tipo de fecha',
        required=False,
        choices=[
            ('inicio', 'Inicio del servicio'),
            ('termino', 'Término del servicio'),
            ('vencimiento', 'Vencimiento del pago'),
            ('pago', 'Fecha de pago completo'),
        ],
        initial='inicio'
    )

    desde = forms.DateField(
        label='Desde',
        required=False,
        widget=forms.DateInput(attrs={
            'type': 'date'
        })
    )

    hasta = forms.DateField(
        label='Hasta',
        required=False,
        widget=forms.DateInput(attrs={
            'type': 'date'
        })
    )

    # ==========================================
    # CLIENTES Y MAQUINARIAS
    # ==========================================

    cliente = forms.ModelChoiceField(
        label='Cliente / Predio',
        queryset=ClientePredio.objects.order_by(
            'nombre', 'apellido'
        ),
        required=False,
        empty_label='Todos los clientes'
    )

    maquinaria = forms.ModelChoiceField(
        label='Maquinaria',
        queryset=Maquinaria.objects.order_by(
            'nombre_equipo'
        ),
        required=False,
        empty_label='Todas las maquinarias'
    )

    tipo_maquinaria = forms.ModelChoiceField(
        label='Tipo de maquinaria',
        queryset=TipoMaquinaria.objects.order_by(
            'nombre_tipo'
        ),
        required=False,
        empty_label='Todos los tipos'
    )

    tipo_servicio = forms.ModelChoiceField(
        label='Tipo de servicio',
        queryset=TipoServicio.objects.order_by('nombre'),
        required=False,
        empty_label='Todos los servicios'
    )

    estado_servicio = forms.ModelChoiceField(
        label='Estado del servicio',
        queryset=EstadoServicio.objects.exclude(
            nombre_estado__iexact='Cancelado'
        ).order_by('nombre_estado'),
        required=False,
        empty_label='Todos los estados'
    )

    # ==========================================
    # INFORMACIÓN FINANCIERA
    # ==========================================

    estado = forms.ChoiceField(
        label='Estado del pago',
        required=False,
        choices=[
            ('', 'Todos los estados'),
            ('Pendiente', 'Pendiente'),
            ('Parcial', 'Parcial'),
            ('Vencido', 'Vencido'),
            ('Pagado', 'Pagado'),
            ('Sin finalizar', 'Sin finalizar'),
        ]
    )

    unidad = forms.ChoiceField(
        label='Modalidad de cobro',
        required=False,
        choices=[
            ('', 'Todas las modalidades'),
            ('hectarea', 'Por hectárea'),
            ('hora', 'Por hora'),
        ]
    )

    monto_minimo = forms.DecimalField(
        label='Monto mínimo (CLP)',
        required=False,
        min_value=0,
        max_digits=20,
        decimal_places=2,
        widget=forms.NumberInput(attrs={
            'placeholder': 'Desde $0'
        })
    )

    monto_maximo = forms.DecimalField(
        label='Monto máximo (CLP)',
        required=False,
        min_value=0,
        max_digits=20,
        decimal_places=2,
        widget=forms.NumberInput(attrs={
            'placeholder': 'Sin límite'
        })
    )

    saldo_minimo = forms.DecimalField(
        label='Saldo mínimo (CLP)',
        required=False,
        min_value=0,
        max_digits=20,
        decimal_places=2,
        widget=forms.NumberInput(attrs={
            'placeholder': 'Desde $0'
        })
    )

    # ==========================================
    # ORDENAMIENTO Y PAGINACIÓN
    # ==========================================

    ordenar = forms.ChoiceField(
        label='Ordenar por',
        required=False,
        choices=[
            ('recientes', 'Más recientes primero'),
            ('antiguos', 'Más antiguos primero'),
            ('monto_mayor', 'Mayor monto facturado'),
            ('monto_menor', 'Menor monto facturado'),
            ('saldo_mayor', 'Mayor saldo pendiente'),
            ('cliente', 'Cliente (A-Z)'),
            ('maquinaria', 'Maquinaria (A-Z)'),
        ],
        initial='recientes'
    )

    por_pagina = forms.ChoiceField(
        label='Registros por página',
        required=False,
        choices=[
            ('10', '10 registros'),
            ('15', '15 registros'),
            ('25', '25 registros'),
            ('50', '50 registros'),
            ('100', '100 registros'),
        ],
        initial='10'
    )

    # ==========================================
    # VALIDACIONES
    # ==========================================

    def clean(self):

        datos = super().clean()

        desde = datos.get('desde')
        hasta = datos.get('hasta')

        monto_minimo = datos.get('monto_minimo')
        monto_maximo = datos.get('monto_maximo')

        if desde and hasta and desde > hasta:
            self.add_error(
                'hasta',
                'La fecha final debe ser posterior o igual a la inicial.'
            )

        if (
            monto_minimo is not None
            and monto_maximo is not None
            and monto_minimo > monto_maximo
        ):
            self.add_error(
                'monto_maximo',
                'El monto máximo debe ser mayor o igual al mínimo.'
            )

        return datos


class FiltrosCobranzaSimpleForm(forms.Form):

    buscar = forms.CharField(
        label='Buscar cliente o maquinaria',
        required=False,
        max_length=100,
        widget=forms.TextInput(attrs={
            'placeholder': 'Nombre, patente o predio...'
        })
    )

    estado = forms.ChoiceField(
        label='Estado del pago',
        required=False,
        choices=[
            ('', 'Todos los estados'),
            ('Pendiente', 'Pendiente'),
            ('Parcial', 'Parcial'),
            ('Vencido', 'Vencido'),
            ('Pagado', 'Pagado'),
            ('Sin finalizar', 'Sin finalizar'),
        ]
    )


class TipoServicioForm(forms.ModelForm):
    class Meta:
        model = TipoServicio
        fields = ('nombre', 'activo', 'tipos_maquinaria')
        widgets = {'tipos_maquinaria': forms.CheckboxSelectMultiple}
        help_texts = {
            'tipos_maquinaria': 'Marca los tipos de equipo que pueden realizar este trabajo.',
        }
        error_messages = {'nombre': {'unique': 'Ya existe un tipo de servicio con este nombre.'}}


class RegistrarMaquinariaForm(CrearMaquinariaForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['id_tipomaquina'].empty_label = 'Selecciona un tipo'
        estado = self.fields['id_estadomaquina']
        if not estado.queryset.exists():
            estado.required = False
            estado.disabled = True
            estado.empty_label = 'Operativa'
            estado.help_text = 'Estado inicial para el primer registro. Puedes desmarcar Máquina activa si corresponde.'

class TipoMaquinariaForm(forms.ModelForm):
    class Meta:
        model = TipoMaquinaria
        fields = ('nombre_tipo',)
        labels = {'nombre_tipo': 'Nombre del tipo'}

    def clean_nombre_tipo(self):
        nombre = self.cleaned_data['nombre_tipo'].strip()
        consulta = TipoMaquinaria.objects.filter(nombre_tipo__iexact=nombre)
        if self.instance and self.instance.pk:
            consulta = consulta.exclude(pk=self.instance.pk)
        if consulta.exists():
            raise forms.ValidationError('Ya existe un tipo de maquinaria con este nombre.')
        return nombre


class MantencionForm(forms.ModelForm):
    class Meta:
        model = Mantencion
        fields = ('fecha', 'descripcion', 'costo', 'proxima_fecha')
        labels = {
            'fecha': 'Fecha de mantención',
            'descripcion': 'Descripción del trabajo realizado',
            'costo': 'Costo (CLP)',
            'proxima_fecha': 'Próxima mantención (opcional)',
        }
        widgets = {
            'fecha': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'descripcion': forms.Textarea(attrs={'rows': 3}),
            'proxima_fecha': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
        }

    def clean_fecha(self):
        fecha = self.cleaned_data['fecha']
        if fecha > timezone.localdate():
            raise forms.ValidationError('La fecha del trabajo realizado no puede estar en el futuro.')
        return fecha

    def clean(self):
        datos = super().clean()
        fecha, proxima = datos.get('fecha'), datos.get('proxima_fecha')
        if fecha and proxima and proxima < fecha:
            self.add_error('proxima_fecha', 'La próxima mantención debe ser en la misma fecha o posterior.')
        return datos
