from abc import ABC, abstractmethod


class Forma(ABC):
    def __init__(self, nome):
        self.nome = nome

    @abstractmethod
    def area(self):
        pass

    def descrever(self):
        return self.nome + " com area " + str(self.area())


class Retangulo(Forma):
    def __init__(self, base, altura):
        super().__init__("retangulo")
        self.base = base
        self.altura = altura

    def area(self):
        return self.base * self.altura


class Quadrado(Retangulo):
    def __init__(self, lado):
        super().__init__(lado, lado)
        self.nome = "quadrado"

    def descrever(self):
        return "[" + super().descrever() + "]"


formas = [Retangulo(2, 3), Quadrado(4)]
for f in formas:
    print(f.descrever())
