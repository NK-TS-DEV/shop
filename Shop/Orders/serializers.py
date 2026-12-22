from rest_framework import serializers
from .models import Order, Product


class OrderSerializer(serializers.ModelSerializer):
    product_id = serializers.PrimaryKeyRelatedField(
        queryset=Product.objects.all(), source="product"
    )

    class Meta:
        model = Order
        fields = ["id", "product_id", "qty"]