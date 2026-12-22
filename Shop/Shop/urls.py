"""
URL configuration for Shop project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path
from Products.views import ProductAPIVIEW,ProductDetailAPI
from Orders.views import CreateOrderAPI, NaiveCreateOrderAPI

urlpatterns = [
    path('admin/', admin.site.urls),

    # Product

    path("api/v1/productlist", ProductAPIVIEW.as_view()),
    path("api/v1/productdetail/<int:pk>", ProductDetailAPI.as_view()),

    # Orders
    path("api/v1/createorders", CreateOrderAPI.as_view()),
    # Buggy version, only for reproducing the race condition
    path("api/v1/createorders-naive", NaiveCreateOrderAPI.as_view()),
]
