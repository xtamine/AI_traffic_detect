import socket
import os
import time

def recevoir(client, n):
    data = b""
    while len(data) < n:
        morceau = client.recv(n - len(data))
        if morceau == b"":
            break
        data = data + morceau
    return data

client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
client.connect(("127.0.0.1", 50000))
print("Connecté au serveur")

noms = os.listdir("images")
debut = time.time()

# 1) Envoyer toutes les images
for nom in noms:
    f = open("images/" + nom, "rb")
    image = f.read()
    f.close()
    client.send(str(len(image)).ljust(16).encode("utf-8"))
    client.sendall(image)

client.send("0".ljust(16).encode("utf-8"))

# 2) Recevoir les résultats (dans le même ordre que l'envoi)
os.makedirs("resultats", exist_ok=True)

meilleur_nom = ""
meilleur_total = -1
somme = 0
cumul = {"Voitures": 0, "Motos": 0, "Bus": 0, "Camions": 0}

for nom in noms:
    taille = int(recevoir(client, 16).decode("utf-8"))
    texte = recevoir(client, taille).decode("utf-8")

    taille = int(recevoir(client, 16).decode("utf-8"))
    img = recevoir(client, taille)

    f = open("resultats/" + nom, "wb")
    f.write(img)
    f.close()
    print(nom, "->", texte)

    total = int(texte.split(" ")[0])
    somme = somme + total
    if total > meilleur_total:
        meilleur_total = total
        meilleur_nom = nom

    # cumul par catégorie : lire le dictionnaire à la fin du texte
    detail = eval(texte[texte.index("{"):])
    for cle in cumul:
        cumul[cle] = cumul[cle] + detail[cle]

client.close()

# 3) Résumé final
print()
print("===== RESUME =====")
print("Images analysées :", len(noms))
print("Total véhicules détectés :", somme)
print("Détail :", cumul)
print("Image la plus chargée :", meilleur_nom, "(", meilleur_total, "véhicules )")
print("Image annotée : resultats/" + meilleur_nom)
print("Temps total :", round(time.time() - debut, 1), "s")