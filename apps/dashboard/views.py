from django.contrib.auth.decorators import login_required
from django.shortcuts import render


@login_required
def dashboard_index(request):
    return render(request, 'pages/dashboard/index.html')