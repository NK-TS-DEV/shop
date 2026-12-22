from rest_framework import generics

from Products.models import Product
from Products.serializers import ProductSerializer


class ProductAPIVIEW(generics.ListCreateAPIView):
    queryset = Product.objects.all()
    serializer_class = ProductSerializer


class ProductDetailAPI(generics.RetrieveUpdateDestroyAPIView):
    queryset = Product.objects.all()
    serializer_class = ProductSerializer
