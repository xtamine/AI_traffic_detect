import socket
import threading
import multiprocessing
from multiprocessing import Pool
import torch
from ultralytics import YOLO

import numpy as np
import cv2

noms = {2: "Voitures", 3: "Motos", 5: "Bus", 7: "Camions"}
NB_PROCESSUS = 4
MAX_CLIENTS = 3

# --- Ressources partagées entre les threads ---
stats = {"images": 0, "vehicules": 0, "clients_actifs": 0, "max_actifs": 0}
verrou_stats = threading.Lock()                 # protège stats (section critique)
sem_clients = threading.Semaphore(MAX_CLIENTS)  # limite à 3 clients en même temps

modele = None

def recevoir(client, n):
    data = b""
    while len(data) < n:
        morceau = client.recv(n - len(data))
        if morceau == b"":
            break
        data = data + morceau
    return data

def init_processus():
    global modele
    torch.set_num_threads(1)
    modele = YOLO("yolov8n.pt")
    image_vide = np.zeros((640, 640, 3), dtype=np.uint8)
    modele(image_vide, verbose=False, device="cpu")
    torch.set_num_threads(1)

def analyser_image(octets):
    img = cv2.imdecode(np.frombuffer(octets, np.uint8), cv2.IMREAD_COLOR)

    torch.set_num_threads(1)
    resultat = modele(img, verbose=False, device="cpu")[0]

    image_annotee = img.copy()
    for box in resultat.boxes:
        classe = int(box.cls[0])
        if classe in (2, 7):
            x1, y1, x2, y2 = box.xyxy[0].tolist()
            cv2.rectangle(image_annotee, (int(x1), int(y1)), (int(x2), int(y2)), (0, 0, 255), 2)

    compteur = {"Voitures": 0, "Motos": 0, "Bus": 0, "Camions": 0}
    for box in resultat.boxes:
        classe = int(box.cls[0])
        if classe in noms:
            compteur[noms[classe]] = compteur[noms[classe]] + 1

    total = compteur["Voitures"] + compteur["Motos"] + compteur["Bus"] + compteur["Camions"]

    if total <= 10:
        niveau = "Faible"
    elif total <= 25:
        niveau = "Modere"
    else:
        niveau = "Eleve"

    cv2.putText(image_annotee, "Trafic : " + niveau + " (" + str(total) + ")",
                (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 2)

    ok, buf = cv2.imencode(".jpg", image_annotee)
    texte = str(total) + " véhicules, trafic " + niveau + " " + str(compteur)
    return texte, buf.tobytes()

def traiterClient(client, infosClient, pool):
    port = str(infosClient[1])
    print("Client", port, ": connecté")

    # Semaphore : essayer d'entrer, sinon attendre une place
    if not sem_clients.acquire(blocking=False):
        print("Client", port, ": serveur plein, EN ATTENTE d'une place...")
        sem_clients.acquire()

    try:
        with verrou_stats:
            stats["clients_actifs"] = stats["clients_actifs"] + 1
            if stats["clients_actifs"] > stats["max_actifs"]:
                stats["max_actifs"] = stats["clients_actifs"]
            print("Client", port, ": démarre | clients actifs :", stats["clients_actifs"], "/", MAX_CLIENTS)

        taches = []
        while True:
            taille = int(recevoir(client, 16).decode("utf-8"))
            if taille == 0:
                break
            image = recevoir(client, taille)
            taches.append(pool.apply_async(analyser_image, (image,)))

        for t in taches:
            texte, image_annotee = t.get()

            # SECTION CRITIQUE : mise à jour des statistiques globales
            total = int(texte.split(" ")[0])
            with verrou_stats:
                stats["images"] = stats["images"] + 1
                stats["vehicules"] = stats["vehicules"] + total

            texte = texte.encode("utf-8")
            client.send(str(len(texte)).ljust(16).encode("utf-8"))
            client.sendall(texte)
            client.send(str(len(image_annotee)).ljust(16).encode("utf-8"))
            client.sendall(image_annotee)

        client.close()
    finally:
        with verrou_stats:
            stats["clients_actifs"] = stats["clients_actifs"] - 1
            print("Client", port, ": terminé | clients actifs :", stats["clients_actifs"])
            print("TOTAL SERVEUR :", stats["images"], "images,",
                  stats["vehicules"], "véhicules | max clients simultanés :", stats["max_actifs"])
        sem_clients.release()      # libère la place pour un client en attente

if __name__ == "__main__":
    multiprocessing.set_start_method("spawn")
    pool = Pool(NB_PROCESSUS, initializer=init_processus)

    serveur = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    serveur.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    serveur.bind(("", 50000))
    serveur.listen(10)
    print("Serveur en écoute sur le port 50000")

    while True:
        client, infosClient = serveur.accept()
        th = threading.Thread(target=traiterClient, args=(client, infosClient, pool))
        th.start()