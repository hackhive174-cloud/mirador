# Muestra lo último guardado: "py -m mirador.guardado"
# Sirve para revisar la base sin instalar nada extra.

from mirador.guardado import db

if __name__ == "__main__":
    con = db.conectar()
    filas = db.ultimas_peticiones(con, 20)
    if not filas:
        print("La base está vacía todavía.")
    for fila in filas:
        status = fila["status"] if fila["status"] is not None else "..."
        tam = len(fila["resp_body"] or b"")
        print(f"#{fila['id']:<4} {fila['fecha']}  {fila['metodo']:<6} {status:<4} {tam:>7} bytes  {fila['url']}")
    con.close()
