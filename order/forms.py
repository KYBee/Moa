from django import forms
from .models import *

class OrderForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = ('store', 'target_time', 'target_people', 'target_money', 'receive_place', 'chat_room')
        widgets = {
            # datetime-local 입력칸은 이 형식이어야 수정 화면에서 기존 값이 보인다.
            'target_time': forms.DateTimeInput(attrs={'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'),
        }
