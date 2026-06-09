from django.urls import path
from .views import SiPREsLoginView, SiPREsLogoutView

app_name = 'accounts'

urlpatterns = [
    path('login/', SiPREsLoginView.as_view(), name='login'),
    path('logout/', SiPREsLogoutView.as_view(), name='logout'),
]