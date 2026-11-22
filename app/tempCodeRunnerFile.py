    int(filtros.cleaned_data.get('por_pagina') or 15)
        if validos else 15