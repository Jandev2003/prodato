# Validación de códigos de barras

La implementación está en [`Barcode`](../app/domain/barcode.py). Admite GTIN de
8, 12, 13 o 14 dígitos y los normaliza a 14 dígitos para guardar y consultar
una representación común.

## Dígito de control

El último dígito es el de control y se verifica con un algoritmo módulo 10:

1. Toma todos los dígitos excepto el último.
2. Desde la derecha, multiplica alternadamente por 3 y 1. El dígito inmediatamente
   anterior al de control siempre se multiplica por 3.
3. Suma los productos.
4. Calcula el dígito esperado: `(10 - suma % 10) % 10`.
5. El código es válido si el resultado coincide con su último dígito.

Si se recorre de izquierda a derecha, el peso inicial depende de la longitud:

| Formato | Dígitos totales | Pesos desde la izquierda, sin el dígito de control |
| --- | --- | --- |
| EAN-8 | 8 | 3, 1, 3, 1, … |
| UPC-A | 12 | 3, 1, 3, 1, … |
| EAN-13 | 13 | 1, 3, 1, 3, … |
| GTIN-14 | 14 | 3, 1, 3, 1, … |

## Ejemplo: 4006381333931

El dígito de control recibido es `1`. Para los primeros 12 dígitos del EAN-13:

```text
4×1 + 0×3 + 0×1 + 6×3 + 3×1 + 8×3 +
1×1 + 3×3 + 3×1 + 3×3 + 9×1 + 3×3
= 4 + 0 + 0 + 18 + 3 + 24 + 1 + 9 + 3 + 9 + 9 + 9
= 89

Dígito esperado = (10 - 89 % 10) % 10 = 1
```

> El operador `%` devuelve el **residuo de la división**, no el cociente.

Coincide con el último dígito, por lo que el código supera la validación.
