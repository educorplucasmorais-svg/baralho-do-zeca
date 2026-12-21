"""Carta do dia: publica os carrosseis de 3 em 3 dias e guarda as metricas das stories.

Nao mexe na fila de cartas, no postar.py nem no publicados.json: tem registro proprio em
posts/carta-do-dia/publicados.json.

    python carta_do_dia.py post [--simular] [pasta]   carrossel do cronograma de hoje (ou a pasta dada)
    python carta_do_dia.py reel [--simular] [pasta]   reel do cronograma de hoje (posts/carta-do-dia/reels)
    python carta_do_dia.py stories                    anota as metricas das stories no ar (e dos reels)
"""
import csv, json, os, re, sys, urllib.parse
from datetime import datetime
import postar as p

BASE = os.path.join("posts", "carta-do-dia")
REG = os.path.join(BASE, "publicados.json")
MET = os.path.join(BASE, "metricas-stories.csv")
CAMPOS_STORY = p.METRICAS_TIPO["story"]

def hoje():
    return datetime.now(p.TZ_BR).strftime("%Y-%m-%d")

def registro():
    return json.load(open(REG, encoding="utf-8")) if os.path.exists(REG) else {}

def pasta_de_hoje():
    with open(os.path.join(BASE, "cronograma-posts.csv"), encoding="utf-8-sig", newline="") as f:
        linhas = [l["pasta"].strip() for l in csv.DictReader(f) if l["data"].strip() == hoje()]
    if len(linhas) > 1:
        p.sair(f"O cronograma tem {len(linhas)} carrosseis para {hoje()}: deixe so um.")
    return linhas[0] if linhas else None

def montar(cfg, pasta):
    d = os.path.join(BASE, pasta)
    slides = sorted(f for f in os.listdir(d) if re.match(r"^\d+\.jpe?g$", f, re.I))
    if not 2 <= len(slides) <= 10:
        p.sair(f"{pasta} tem {len(slides)} slides; o carrossel aceita de 2 a 10.")
    for s in slides:
        with open(os.path.join(d, s), "rb") as f:
            if f.read(3) != b"\xff\xd8\xff":
                p.sair(f"{pasta}/{s} nao e um JPEG de verdade.")
    legenda = open(os.path.join(d, "legenda.txt"), encoding="utf-8").read().split(p.SEPARADOR_ALT)[0].strip()
    if not legenda or len(legenda) > 2200:
        p.sair(f"A legenda de {pasta} precisa ter de 1 a 2200 caracteres (tem {len(legenda)}).")
    urls = [cfg["URL_BASE"] + urllib.parse.quote(f"carta-do-dia/{pasta}/{s}") for s in slides]
    return urls, legenda

def cmd_post(simular, pasta):
    cfg = p.ler_config()
    pasta = pasta or pasta_de_hoje()
    if not pasta:
        print(f"Nenhum carrossel da carta do dia para {hoje()}.")
        return
    reg = registro()
    if pasta in reg:
        print(f"{pasta} ja saiu em {reg[pasta]['quando']}. Nada a fazer.")
        return
    urls, legenda = montar(cfg, pasta)
    print(f"> {pasta}: {len(urls)} slides | {legenda.splitlines()[0][:80]}")
    if simular:
        print("  (simulacao: nada foi publicado)")
        return
    ruins = [u for u in urls if not p.url_acessivel(u)[0]]
    if ruins:
        p.sair("Imagens que nao abrem: " + ", ".join(ruins))
    ig, usuario = p.minha_conta(cfg)
    filhos = [p.chamar(cfg, "POST", f"{ig}/media", {"image_url": u, "is_carousel_item": True})["id"] for u in urls]
    for i, fid in enumerate(filhos, 1):
        p.esperar_pronto(cfg, fid, f"do slide {i}")
    cid = p.chamar(cfg, "POST", f"{ig}/media", {"media_type": "CAROUSEL", "children": ",".join(filhos), "caption": legenda})["id"]
    p.esperar_pronto(cfg, cid, "do carrossel")
    mid = p.chamar(cfg, "POST", f"{ig}/media_publish", {"creation_id": cid})["id"]
    reg[pasta] = {"media_id": mid, "quando": datetime.now(p.TZ_BR).isoformat(timespec="minutes")}
    json.dump(reg, open(REG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"  PUBLICADO em @{usuario} (id {mid})")

REELS = os.path.join(BASE, "reels")
MET_REELS = os.path.join(BASE, "metricas-reels.csv")

def cmd_reel(simular, pasta):
    """Reel da carta do dia: mesmo jeito de publicar do postar.py (so na aba Reels), registro proprio."""
    cfg = p.ler_config()
    if not pasta:
        with open(os.path.join(REELS, "cronograma-reels.csv"), encoding="utf-8-sig", newline="") as f:
            hoje_ = [l["pasta"].strip() for l in csv.DictReader(f) if l["data"].strip() == hoje()]
        pasta = hoje_[0] if hoje_ else None
    if not pasta:
        print(f"Nenhum reel da carta do dia para {hoje()}.")
        return
    chave = "reels/" + pasta
    reg = registro()
    if chave in reg:
        print(f"{pasta} ja saiu em {reg[chave]['quando']}. Nada a fazer.")
        return
    d = os.path.join(REELS, pasta)
    mp4 = os.path.join(d, "reel.mp4")
    legenda = open(os.path.join(d, "reel-legenda.txt"), encoding="utf-8").read().strip()
    info = json.load(open(os.path.join(d, "reel.json"), encoding="utf-8"))
    if not os.path.exists(mp4) or not legenda or len(legenda) > 2200:
        p.sair(f"{pasta} precisa de reel.mp4 e de uma legenda de 1 a 2200 caracteres.")
    print(f"> reel {pasta} ({os.path.getsize(mp4)/1e6:.1f} MB, {info.get('formato')}) | {legenda.splitlines()[0][:80]}")
    if simular:
        print("  (simulacao: nada foi publicado)")
        return
    ig, usuario = p.minha_conta(cfg)
    dados = {"media_type": "REELS", "upload_type": "resumable", "caption": legenda, "share_to_feed": False}
    if info.get("thumb_offset"):
        dados["thumb_offset"] = int(info["thumb_offset"])
    try:
        cid = p.chamar(cfg, "POST", f"{ig}/media", dados)["id"]
        p.enviar_video(cfg, cid, mp4)
    except RuntimeError as e:      # plano B: a Meta baixa o video do link publico
        print(f"  upload direto falhou ({e}); tentando pelo link do repositorio...")
        dados.pop("upload_type")
        dados["video_url"] = cfg["URL_BASE"] + urllib.parse.quote(f"carta-do-dia/reels/{pasta}/reel.mp4")
        cid = p.chamar(cfg, "POST", f"{ig}/media", dados)["id"]
    p.esperar_pronto(cfg, cid, "do reel", limite_s=900, intervalo=20)
    mid = p.chamar(cfg, "POST", f"{ig}/media_publish", {"creation_id": cid})["id"]
    reg[chave] = {"media_id": mid, "quando": datetime.now(p.TZ_BR).isoformat(timespec="minutes")}
    json.dump(reg, open(REG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"  REEL PUBLICADO em @{usuario} (id {mid})")

def metricas_reels(cfg):
    campos = p.METRICAS_TIPO["reel"]
    linhas = []
    for chave, r in sorted(registro().items()):
        if not chave.startswith("reels/"):
            continue
        vals, erro = p.ler_insights(cfg, r["media_id"], "reel")
        if erro:
            print(f"  (metricas de {chave}: {erro})")
        vals = vals or {}
        linhas.append({"coleta": datetime.now(p.TZ_BR).isoformat(timespec="minutes"), "pasta": chave[6:],
                       "media_id": r["media_id"], "publicado": r["quando"], **{m: vals.get(m, "") for m in campos}})
    if linhas:
        with open(MET_REELS, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, ["coleta", "pasta", "media_id", "publicado"] + campos)
            w.writeheader(); w.writerows(linhas)
        print(f"{len(linhas)} reels da carta do dia anotados em {MET_REELS}.")

def cmd_stories():
    """Stories somem das metricas em 24h: anota as que estao no ar (uma linha por story, a ultima leitura vale)."""
    cfg = p.ler_config()
    ig = p.minha_conta(cfg)[0]
    no_ar = p.chamar(cfg, "GET", f"{ig}/stories", consulta={"fields": "id,timestamp,permalink"}).get("data", [])
    linhas = {}
    if os.path.exists(MET):
        with open(MET, encoding="utf-8", newline="") as f:
            linhas = {l["media_id"]: l for l in csv.DictReader(f)}
    for s in no_ar:
        vals = {}
        for m in CAMPOS_STORY:
            try:
                for d in p.chamar(cfg, "GET", f"{s['id']}/insights", consulta={"metric": m}).get("data", []):
                    vals[d["name"]] = p._valor(d)
            except RuntimeError:
                pass
        linhas[s["id"]] = {"coleta": datetime.now(p.TZ_BR).isoformat(timespec="minutes"), "media_id": s["id"],
                           "publicado": s.get("timestamp", ""), **{m: vals.get(m, "") for m in CAMPOS_STORY}}
        print(f"  story {s['id']}: {vals}")
    with open(MET, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, ["coleta", "media_id", "publicado"] + CAMPOS_STORY)
        w.writeheader()
        w.writerows(sorted(linhas.values(), key=lambda l: l["publicado"]))
    print(f"{len(no_ar)} stories no ar anotadas em {MET}.")
    metricas_reels(cfg)

if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["post"]:
        cmd_post("--simular" in a, next((x for x in a[1:] if not x.startswith("--")), None))
    elif a[:1] == ["reel"]:
        cmd_reel("--simular" in a, next((x for x in a[1:] if not x.startswith("--")), None))
    elif a[:1] == ["stories"]:
        cmd_stories()
    else:
        print(__doc__)
