from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.response import Response

from Products.models import Product
from .serializers import OrderSerializer


def not_enough_stock(qty, available):
    return Response(
        {"detail": f"Not enough stock: requested {qty}, available {available}"},
        status=status.HTTP_409_CONFLICT,
    )


class CreateOrderAPI(generics.CreateAPIView):
    """Fixed version: the check and the decrement run under a row lock."""

    serializer_class = OrderSerializer

    def post(self, request, *args, **kwargs):
        serializer = OrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        product = serializer.validated_data["product"]
        qty = serializer.validated_data["qty"]

        with transaction.atomic():
            # SELECT ... FOR UPDATE: concurrent requests for this product wait here
            # until the current transaction commits, then read the fresh stock.
            product = get_object_or_404(Product.objects.select_for_update(), pk=product.pk)

            if product.stock < qty:
                return not_enough_stock(qty, product.stock)

            product.stock -= qty
            product.save(update_fields=["stock"])
            serializer.save()

        return Response(serializer.data, status=status.HTTP_201_CREATED)


class NaiveCreateOrderAPI(generics.CreateAPIView):
    """
    BUGGY on purpose: kept only to reproduce the race condition ("before").
    Read, check and save are separate steps with no transaction and no lock.
    """

    serializer_class = OrderSerializer

    def post(self, request, *args, **kwargs):
        serializer = OrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        product = serializer.validated_data["product"]
        qty = serializer.validated_data["qty"]

        product = get_object_or_404(Product, pk=product.pk)  # read
        if product.stock < qty:  # check
            return not_enough_stock(qty, product.stock)

        product.stock -= qty  # act on a possibly stale value
        product.save(update_fields=["stock"])
        serializer.save()

        return Response(serializer.data, status=status.HTTP_201_CREATED)
