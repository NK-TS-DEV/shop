from django.db import transaction
from rest_framework import generics, status
from rest_framework.response import Response

from Products.models import Product
from .serializers import OrderSerializer



class CreateOrderAPI(generics.CreateAPIView):
    serializer_class = OrderSerializer

    def post(self, request, *args, **kwargs):
        serializer = OrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        product = serializer.validated_data["product"]
        qty = serializer.validated_data["qty"]

        with transaction.atomic():
            product = Product.objects.select_for_update().get(pk=product.pk)

            if product.stock < qty:
                return Response(
                    {"detail": "Don`t have enough"},
                    status=status.HTTP_409_CONFLICT,
                )

            product.stock = product.stock - qty
            product.save()
            serializer.save()

        return Response(serializer.data, status=status.HTTP_201_CREATED)