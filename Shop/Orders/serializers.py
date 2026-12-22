from rest_framework import serializers
from .models import Order, Product


class OrderSerializer(serializers.ModelSerializer):
    product_id = serializers.PrimaryKeyRelatedField(
        queryset=Product.objects.all(), source="product"
    )
    # PositiveIntegerField allows 0, so require at least one item explicitly.
    qty = serializers.IntegerField(min_value=1)

    class Meta:
        model = Order
        fields = ["id", "product_id", "qty"]
