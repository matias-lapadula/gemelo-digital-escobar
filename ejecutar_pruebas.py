"""
Ejecuta todas las pruebas automáticas del proyecto (carpeta pruebas/).

Uso (en la carpeta del proyecto):
    py ejecutar_pruebas.py

No usa internet ni la base de datos real: todas las pruebas trabajan con datos
simulados (lecturas de clima, una base falsa en memoria y un reloj simulado).
Termina con código 0 si todas pasan y con código 1 si alguna falla.
"""

import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent

if __name__ == "__main__":
    pruebas = unittest.defaultTestLoader.discover(str(RAIZ / "pruebas"), top_level_dir=str(RAIZ))
    resultado = unittest.TextTestRunner(verbosity=2).run(pruebas)
    sys.exit(0 if resultado.wasSuccessful() else 1)
