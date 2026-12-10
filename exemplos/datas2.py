class C:
    def __init__(self, f: dict[int, str]):
        self.f = f if f else {}

    def mostra(self, mes: int):
        print(" " * (3 * mes), end="")
        for dia in range(1, 4):
            print(f"{dia:2}", end=" ")
        print()
        print("-" * 5 + "|")

d: dict[int, str] = {}
c = C(d)
c.mostra(2)
print(len(c.f))
