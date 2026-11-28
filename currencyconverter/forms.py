from django import forms
from currencyconverter import models

class UVAForm(forms.Form):
    amount_cuota = forms.FloatField(label="Monto cuota")
    amount_deuda = forms.FloatField(label="Monto deuda")