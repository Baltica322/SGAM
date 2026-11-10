from django import forms
from .models import Servicio, ClientePredio, Maquinaria, EstadoMaquina, TipoMaquinaria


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

        self.fields['id_maquinaria'].queryset = (
            Maquinaria.objects.filter(maquina_activa=True)
        )

        self.fields['id_clientepredio'].queryset = (
            ClientePredio.objects.all()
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

        if inicio and termino and termino <= inicio:
            self.add_error(
                'fecha_termino',
                'La fecha de término debe ser posterior a la fecha de inicio.'
            )

        if hectareas is not None and hectareas <= 0:
            self.add_error(
                'h_trabajadas',
                'La cantidad de hectáreas debe ser mayor que cero.'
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
