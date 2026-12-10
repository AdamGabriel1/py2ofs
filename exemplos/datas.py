class Cal:
    def __init__(self):
        self.eventos = {}

    def add(self, data, ev):
        if data in self.eventos:
            self.eventos[data].append(ev)
        else:
            self.eventos[data] = [ev]

    def rm(self, data, ev):
        if data in self.eventos and ev in self.eventos[data]:
            self.eventos[data].remove(ev)
            if not self.eventos[data]:
                del self.eventos[data]

    def ver(self, data):
        if data in self.eventos:
            print(f"Eventos em {data}:")
            for e in self.eventos[data]:
                print(e)

def linha(n):
    for i in range(n):
        print(i, end=" ")
    print()
    print("fim")

def nome(s):
    print(s.capitalize())

c = Cal()
c.add(1, "um")
c.add(1, "dois")
c.add(2, "x")
c.rm(1, "um")
c.ver(1)
c.ver(2)
linha(4)
nome("aNA maria")
