"""Client 2D de Mechs : rendu, caméra, éditeur de méchas.

Le client ne simule rien : il affiche l'état diffusé par le serveur
(REST polling) et envoie les actions du joueur. Lancement :
    python -m client.app --server http://IP_SERVEUR:8000 --token SECRET
"""
