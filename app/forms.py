from django import forms
from .models import Servicio, ClientePredio, Maquinaria, EstadoMaquina, TipoMaquinaria
from django.db.models import Q


class CrearArriendoForm(forms.ModelForm):

    class Meta:
        model = Servicio

        fields = [
            'id_clientepredio',
            'id_maquinaria',
            'fecha_inicio',
            'fecha_termino',
            'h_trabajadas',
        ]

        labels = {
            'id_clientepredio': 'Cliente / Predio',
            'id_maquinaria': 'Maquinaria',
            'fecha_inicio': 'Fecha de inicio',
            'fecha_termino': 'Fecha de término (opcional)',
            'h_trabajadas': 'Cantidad de hectáreas',
        }

        widgets = {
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

        # Máquinas habilitadas y operativas.
        maquinas_permitidas = Q(
            maquina_activa=True,
            id_estadomaquina__nombre_estado__iexact='Operativa'
        )

        # En edición, conservar la máquina ya asignada.
        if self.instance.pk and self.instance.id_maquinaria_id:
            maquinas_permitidas |= Q(
                pk=self.instance.id_maquinaria_id
            )

        self.fields['id_maquinaria'].queryset = (
            Maquinaria.objects.filter(maquinas_permitidas)
            .distinct()
            .order_by('nombre_equipo')
        )

        self.fields['id_clientepredio'].queryset = (
            ClientePredio.objects.all()
            .order_by('nombre', 'apellido')
        )

        self.fields['fecha_inicio'].input_formats = [
            '%Y-%m-%dT%H:%M'
        ]

        self.fields['fecha_termino'].input_formats = [
            '%Y-%m-%dT%H:%M'
        ]

        self.fields['fecha_termino'].required = False

    def clean(self):
        cleaned_data = super().clean()

        inicio = cleaned_data.get('fecha_inicio')
        termino = cleaned_data.get('fecha_termino')
        hectareas = cleaned_data.get('h_trabajadas')
        maquinaria = cleaned_data.get('id_maquinaria')

        # 1. Validar orden de las fechas.
        if inicio and termino and termino <= inicio:
            self.add_error(
                'fecha_termino',
                'La fecha de término debe ser posterior a la fecha de inicio.'
            )

        # 2. Validar superficie.
        if hectareas is not None and hectareas <= 0:
            self.add_error(
                'h_trabajadas',
                'La cantidad de hectáreas debe ser mayor que cero.'
            )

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
                    'Esta maquinaria ya tiene un arriendo '
                    'registrado que coincide con las fechas seleccionadas.'
                )

        return cleaned_data



class CrearMaquinariaForm(forms.ModelForm):

    class Meta:
        model = Maquinaria

        fields = [
            'nombre_equipo',
            'patente',
            'id_tipomaquina',
            'id_estadomaquina',
            'tarifa_hectarea',
            'maquina_activa',
        ]

        labels = {
            'nombre_equipo': 'Nombre del equipo',
            'patente': 'Patente',
            'id_tipomaquina': 'Tipo de maquinaria',
            'id_estadomaquina': 'Estado de la máquina',
            'tarifa_hectarea': 'Tarifa por hectárea',
            'maquina_activa': 'Máquina activa',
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

    def clean_tarifa_hectarea(self):
        tarifa = self.cleaned_data['tarifa_hectarea']

        if tarifa <= 0:
            raise forms.ValidationError(
                'La tarifa debe ser mayor que cero.'
            )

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
