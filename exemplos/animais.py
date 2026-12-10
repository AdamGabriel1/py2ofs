class Animal:
    def __init__(self, nome: str, patas: int):
        self.nome = nome
        self.patas = patas

    def falar(self) -> str:
        return self.nome + " faz som"

    def definir_nome(self, novo: str):
        self.nome = novo


class Cachorro:
    def __init__(self, nome: str, idade: int = 3):
        self.nome = nome
        self.idade = idade
        self.latidos = 0

    def latir(self, vezes: int):
        cont = 0
        while cont < vezes:
            self.latidos += 1
            cont += 1
        if self.latidos > 5:
            print("muito", "barulho")
        elif self.latidos == 0:
            print("quieto")
        else:
            print(f"latidos: {self.latidos}")


a = Animal("Rex", 4)
print(a.falar())
for i in range(3):
    print(i)
c = Cachorro("Bolinha")
c.latir(2)
