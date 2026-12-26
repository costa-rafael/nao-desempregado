#!/usr/bin/env python3
"""Deduplicação de ofertas (referência para a tarefa emprego-sintra-diario).

Uso:
  python3 dedup.py novas.json [existentes.json]   -> imprime JSON {"manter": [...], "duplicadas": [...]}
  python3 dedup.py --test                         -> corre os testes

novas.json: lista de ofertas (titulo, empresa, local, url, fonte, email, resumo, dataPublicacao/dataEncontrada, ...).
existentes.json: lista de documentos da coleção "ofertas" (só "data" de cada um, ou {id, data}).
Só usa a biblioteca padrão. Não faz pedidos de rede.
"""
import json
import re
import sys
import unicodedata
from datetime import date, datetime
from urllib.parse import urlsplit, parse_qsl, urlencode

JANELA_DIAS = 30

AGREGADORES = {
    "jobsora", "jooble", "indeed", "simplyhired", "careerjet", "talent", "linkedin",
    "net-empregos", "netempregos", "olx", "sapo", "expressoemprego", "portalemprego",
    "jobted", "whatjobs", "trovit", "glassdoor",
}

SUFIXOS_EMPRESA = {
    "lda", "limitada", "sa", "s a", "unipessoal", "sgps", "portugal", "pt", "corporation",
    "corp", "inc", "plc", "ltd", "group", "sociedade", "comercio", "retail", "e filhos",
}
ALIAS_EMPRESA = {
    "sportzone": "sport zone", "spz": "sport zone", "sprinter sport zone": "sport zone",
    "mc sonae": "continente", "modelo continente": "continente", "sonae mc": "continente",
    "jeronimo martins": "pingo doce", "burger king": "burger king",
    "valverde sintra palacio de seteais": "palacio de seteais",
    "tivoli palacio de seteais": "palacio de seteais",
    "fundacao cultursintra": "cultursintra", "quinta da regaleira": "cultursintra",
    "parques de sintra monte da lua": "parques de sintra",
}

# Grupos de sinónimos de função -> chave canónica (ordem importa: mais específicos primeiro)
SINONIMOS_FUNCAO = [
    ("subgerente", ["subgerente", "sub gerente", "adjunto de loja", "assistant store manager"]),
    ("caixa", ["operador de caixa", "operadora de caixa", "caixa", "cashier"]),
    ("repositor", ["repositor", "reposicao", "operador de reposicao", "stock"]),
    ("rececionista", ["rececionista", "recepcionista", "rececao", "recepcao", "front office", "front desk", "recepcionist", "receptionist"]),
    ("monitor", ["monitor", "animador", "animacao", "animadora"]),
    ("guia", ["guia turistico", "guia", "tour guide", "tour leader"]),
    ("bilheteira", ["bilheteira", "bilheteiro", "ticketing", "assistente de bilheteira"]),
    ("suporte_ti", ["helpdesk", "help desk", "suporte informatico", "it support", "tecnico de suporte", "service desk"]),
    ("promotor", ["promotor", "promotora", "brand ambassador"]),
    ("assistente_loja", ["operador de loja", "assistente de loja", "colaborador de loja", "colaboradora de loja",
                         "assistente de vendas", "vendedor", "vendedora", "sales assistant", "store assistant",
                         "conselheiro de vendas", "operador loja", "colaborador", "assistente de moda",
                         "addetto alle vendite", "livreiro", "retail assistant"]),
]
RUIDO_FUNCAO = [
    r"\(?m\s*/\s*f(\s*/\s*d)?\)?", r"\(a\)", r"/a\b", r"\bpart[\s-]?time\b", r"\bfull[\s-]?time\b",
    r"\bfins? de semana\b", r"\bweekend\b", r"\breforco( de)? natal\b", r"\bnatal\b", r"\b\d+\s*h\b",
    r"\btemporario\b", r"\bsazonal\b",
]

# Localidade -> freguesia (concelho de Sintra, 11 freguesias)
FREGUESIAS = {
    "algueirao-mem martins": ["algueirao", "mem martins", "tapada das merces", "merces", "recoveiro"],
    "rio de mouro": ["rio de mouro", "rinchoa", "fitares", "alegro sintra", "forum sintra", "alto do forte", "albarraque"],
    "agualva e mira-sintra": ["agualva", "mira sintra", "mira-sintra"],
    "cacem e sao marcos": ["cacem", "sao marcos"],
    "massama e monte abraao": ["massama", "monte abraao"],
    "queluz e belas": ["queluz", "belas", "pendao"],
    "casal de cambra": ["casal de cambra"],
    "colares": ["colares", "azoia", "praia das macas", "almocageme"],
    "sao joao das lampas e terrugem": ["terrugem", "sao joao das lampas", "magoito"],
    "almargem do bispo, pero pinheiro e montelavar": ["almargem do bispo", "pero pinheiro", "montelavar", "dona maria"],
    "sintra (uf)": ["sao pedro de penaferrim", "penaferrim", "portela de sintra", "estefania", "beloura",
                    "linho", "seteais", "penha longa", "regaleira", "sao martinho", "santa maria e sao miguel",
                    "vila de sintra", "sintra vila", "sintra (vila)", "lourel", "abrunheira", "ranholas"],
}
CONCELHO_GENERICO = "sintra"  # só "Sintra": agregadores usam-no para o concelho todo -> compatível com qualquer freguesia

STOP = set("a o e de da do das dos em para com por um uma os as no na nos nas que se ao ou the and of to for in".split())


def sem_acentos(s):
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c))


def norm_texto(s):
    s = sem_acentos(s).lower()
    s = re.sub(r"[^a-z0-9@./\- ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def norm_empresa(s):
    s = re.sub(r"\([^)]*\)", " ", s or "")          # "D'accord (loja de tecnologia)" -> "D'accord"
    s = norm_texto(s).replace(".", " ").replace("-", " ")
    s = re.sub(r"\s+", " ", s).strip()
    for alias, canon in ALIAS_EMPRESA.items():
        if s == alias or s.startswith(alias + " "):
            return canon
    toks = s.split()
    while toks and (toks[-1] in SUFIXOS_EMPRESA or " ".join(toks[-2:]) in SUFIXOS_EMPRESA):
        toks = toks[:-2] if " ".join(toks[-2:]) in SUFIXOS_EMPRESA else toks[:-1]
    s = " ".join(toks)
    return ALIAS_EMPRESA.get(s, s)


def norm_funcao(titulo):
    t = norm_texto(titulo)
    t = re.sub(r"[|\[\]]", " ", t)
    for r in RUIDO_FUNCAO:
        t = re.sub(r, " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    for canon, termos in SINONIMOS_FUNCAO:
        for termo in termos:
            if re.search(r"\b" + re.escape(termo) + r"\b", t):
                return canon
    return t


def norm_local(local):
    l = norm_texto(local).replace("-", " ")
    for freg, termos in FREGUESIAS.items():
        for termo in termos:
            if re.search(r"\b" + re.escape(termo.replace("-", " ")) + r"\b", l):
                return freg
    if re.search(r"\bsintra\b", l):
        return CONCELHO_GENERICO
    return l or CONCELHO_GENERICO


def locais_compativeis(a, b):
    return a == b or CONCELHO_GENERICO in (a, b)


def norm_url(u):
    if not u:
        return ""
    p = urlsplit(u.strip())
    host = p.netloc.lower().removeprefix("www.")
    q = [(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith(("utm_", "ref", "src", "from", "gclid", "fbclid"))]
    path = p.path.rstrip("/")
    return host + path + ("?" + urlencode(sorted(q)) if q else "")


def norm_email(e):
    return (e or "").strip().lower()


def telefones(texto):
    nums = re.findall(r"(?:\+351\s?)?(9[1236]\d[\s.]?\d{3}[\s.]?\d{3}|2\d{2}[\s.]?\d{3}[\s.]?\d{3})", texto or "")
    return {re.sub(r"\D", "", n) for n in nums}


def palavras(s):
    return {w for w in norm_texto(s).split() if w not in STOP and len(w) > 2}


def similaridade(a, b):
    A, B = palavras(a), palavras(b)
    if not A or not B:
        return 0.0
    return len(A & B) / len(A | B)


def e_agregador(o):
    f = norm_texto(o.get("fonte", "")) + " " + norm_url(o.get("url", ""))
    return any(a in f for a in AGREGADORES)


def data_de(o):
    for k in ("dataPublicacao", "dataEncontrada"):
        v = o.get(k)
        if v:
            try:
                return datetime.strptime(str(v)[:10], "%Y-%m-%d").date()
            except ValueError:
                pass
    return None


def dentro_janela(a, b, dias=JANELA_DIAS):
    da, db = data_de(a), data_de(b)
    return da is None or db is None or abs((da - db).days) <= dias


def chave(o):
    return {
        "empresa": norm_empresa(o.get("empresa", "")),
        "funcao": norm_funcao(o.get("titulo", "")),
        "local": norm_local(o.get("local", "")),
        "url": norm_url(o.get("url", "")),
        "email": norm_email(o.get("email", "")),
        "tel": telefones(" ".join(str(o.get(k, "")) for k in ("resumo", "carta", "contacto"))),
        "texto": " ".join(str(o.get(k, "")) for k in ("titulo", "resumo")),
    }


def sao_duplicadas(a, b):
    """Devolve (bool, motivo)."""
    if not dentro_janela(a, b):
        return False, "fora da janela de 30 dias"
    ka, kb = chave(a), chave(b)
    if ka["url"] and ka["url"] == kb["url"]:
        return True, "mesmo URL"
    mesma_funcao = ka["funcao"] == kb["funcao"]
    local_ok = locais_compativeis(ka["local"], kb["local"])
    empresa_ok = bool(ka["empresa"]) and ka["empresa"] == kb["empresa"]
    if empresa_ok and mesma_funcao and local_ok:
        return True, "mesma empresa+função+local"
    if mesma_funcao and ((ka["email"] and ka["email"] == kb["email"]) or (ka["tel"] & kb["tel"])):
        return True, "mesmo contacto e função"
    sim = similaridade(ka["texto"], kb["texto"])
    if empresa_ok and local_ok and sim >= 0.6:
        return True, f"mesma empresa e texto semelhante ({sim:.2f})"
    if mesma_funcao and local_ok and sim >= 0.75 and (not ka["empresa"] or not kb["empresa"]):
        return True, f"texto quase igual sem empresa ({sim:.2f})"
    return False, ""


def preferencia(o):
    """Maior = melhor representante do grupo."""
    p = 0
    if norm_email(o.get("email")):
        p += 4
    if not e_agregador(o):
        p += 3
    if (o.get("url") or "").startswith("https://"):
        p += 1
    d = data_de(o)
    p += (d.toordinal() / 1e6) if d else 0  # desempate: mais recente
    return p


def deduplicar(novas, existentes=()):
    """Agrupa as novas entre si e compara com as existentes.
    Devolve {"manter": [oferta com fontesDuplicadas], "duplicadas": [{oferta, de, motivo}]}."""
    existentes = [e.get("data", e) | ({"_id": e["id"]} if "id" in e else {}) for e in existentes]
    manter, duplicadas = [], []
    grupos = []  # cada grupo: lista de ofertas novas
    for o in novas:
        alvo = next((e for e in existentes if sao_duplicadas(o, e)[0]), None)
        if alvo is not None:
            duplicadas.append({"oferta": o, "de": alvo.get("_id") or alvo.get("url"), "motivo": "já existe na webapp: " + sao_duplicadas(o, alvo)[1]})
            continue
        for g in grupos:
            # junta só se for duplicada de alguém do grupo e não colidir em freguesia com nenhum
            # (evita que um "Sintra" genérico de agregador junte lojas de freguesias diferentes)
            lo = norm_local(o.get("local", ""))
            if any(sao_duplicadas(o, x)[0] for x in g) and all(
                    locais_compativeis(lo, norm_local(x.get("local", ""))) for x in g):
                g.append(o)
                break
        else:
            grupos.append([o])
    for g in grupos:
        g = sorted(g, key=preferencia, reverse=True)
        melhor = dict(g[0])
        extra = [{"fonte": x.get("fonte", ""), "url": x.get("url", "")} for x in g[1:]]
        if extra:
            melhor["fontesDuplicadas"] = (melhor.get("fontesDuplicadas") or []) + extra
            if not melhor.get("email"):
                melhor["email"] = next((x["email"] for x in g[1:] if x.get("email")), "")
            for x in g[1:]:
                duplicadas.append({"oferta": x, "de": melhor.get("url"), "motivo": sao_duplicadas(x, melhor)[1] or "mesmo grupo"})
        manter.append(melhor)
    return {"manter": manter, "duplicadas": duplicadas}


# ---------------------------------------------------------------- testes
def _testes():
    ok = 0

    def check(cond, msg):
        nonlocal ok
        assert cond, msg
        ok += 1

    check(norm_empresa("Holmes Place Portugal, Lda.") == "holmes place", norm_empresa("Holmes Place Portugal, Lda."))
    check(norm_empresa("D'accord (loja de tecnologia)") == norm_empresa("D'ACCORD"), "parênteses")
    check(norm_empresa("SportZone") == "sport zone" and norm_empresa("Sport Zone S.A.") == "sport zone", "alias sport zone")
    check(norm_empresa("Lidl & Cia") == norm_empresa("LIDL & CIA"), "maiúsculas")
    check(norm_funcao("Operador/a de Loja (28h)") == "assistente_loja", norm_funcao("Operador/a de Loja (28h)"))
    check(norm_funcao("Assistente de Loja (M/F) SPZ Sintra Alegro") == "assistente_loja", "assistente loja")
    check(norm_funcao("Colaborador de loja - part-time fim de semana") == "assistente_loja", "colaborador")
    check(norm_funcao("Operadora de Caixa") == "caixa", "caixa")
    check(norm_funcao("Recepcionista (part-time)") == norm_funcao("Rececionista"), "rececionista")
    check(norm_local("C.C. Alegro Sintra, Rio de Mouro") == "rio de mouro", "alegro")
    check(norm_local("Forum Sintra") == "rio de mouro", "forum = alegro")
    check(norm_local("Agualva-Cacém") == "agualva e mira-sintra", norm_local("Agualva-Cacém"))
    check(norm_local("Quinta da Beloura, Sintra") == "sintra (uf)", "beloura")
    check(norm_local("Sintra") == "sintra" and locais_compativeis("sintra", "rio de mouro"), "genérico")
    check(not locais_compativeis("queluz e belas", "rio de mouro"), "freguesias diferentes")
    check(norm_url("https://www.x.pt/oferta/1/?utm_source=a") == norm_url("http://x.pt/oferta/1"), "url")
    check(similaridade("Procuramos assistente de loja para fins de semana no Alegro",
                       "Procuramos assistente de loja para fins de semana Alegro Sintra") > 0.6, "similaridade")

    a = {"titulo": "Assistente de Loja (part-time)", "empresa": "Sport Zone", "local": "Alegro Sintra",
         "url": "https://job-boards.eu.greenhouse.io/sprintersportspt/jobs/5032122101", "fonte": "Greenhouse (site da Sport Zone)",
         "email": "", "dataPublicacao": "2026-12-18"}
    b = {"titulo": "Assistente de Vendas Desportivas | Part-Time", "empresa": "SportZone", "local": "Sintra",
         "url": "https://pt.jobsora.com/oferta-1", "fonte": "Jobsora", "email": "", "dataPublicacao": "2026-12-19"}
    c = {"titulo": "Assistente de Loja", "empresa": "Sport Zone", "local": "Queluz", "url": "https://x.pt/2",
         "fonte": "Indeed", "dataPublicacao": "2026-12-19"}
    d = {"titulo": "Vendedor (m/f) part-time", "empresa": "Aldo", "local": "Alegro Sintra", "url": "https://alegro.pt/alegro-sintra/recrutamento/",
         "fonte": "Alegro Sintra (recrutamento)", "email": "loja@example.com", "dataPublicacao": "2026-12-20"}
    e = {"titulo": "Assistente de Loja Aldo", "empresa": "ALDO Portugal, Lda", "local": "Rio de Mouro", "url": "https://pt.jobsora.com/oferta-9",
         "fonte": "Jobsora", "email": "", "dataPublicacao": "2026-12-15"}
    velho = dict(a, url="https://outro.pt/1", dataPublicacao="2026-10-01")

    check(sao_duplicadas(a, b)[0], "Sport Zone Alegro vs agregador Sintra")
    check(not sao_duplicadas(a, c)[0], "Sport Zone outra freguesia")
    check(not sao_duplicadas(a, velho)[0], "janela 30 dias")
    check(sao_duplicadas(d, e)[0], "Aldo")

    r = deduplicar([b, a, c, e, d])
    check(len(r["manter"]) == 3, f"esperava 3, veio {len(r['manter'])}")
    sz = next(x for x in r["manter"] if x["empresa"] in ("Sport Zone", "SportZone") and "jobs" in x["url"] and norm_local(x["local"]) != "queluz e belas")
    check(sz["fonte"].startswith("Greenhouse") and sz["fontesDuplicadas"][0]["fonte"] == "Jobsora", "preferir fonte direta")
    aldo = next(x for x in r["manter"] if norm_empresa(x["empresa"]) == "aldo")
    check(aldo["email"] == "loja@example.com", "preferir a que tem email")

    existente = {"id": "sport-zone-assistente-loja-alegro-20261220", "data": dict(a, dataEncontrada="2026-12-20")}
    r2 = deduplicar([b], [existente])
    check(not r2["manter"] and r2["duplicadas"][0]["de"] == existente["id"], "duplicada da webapp")
    print(f"OK: {ok} verificações passaram")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--test":
        _testes()
    elif len(sys.argv) >= 2:
        novas = json.load(open(sys.argv[1], encoding="utf-8"))
        exist = json.load(open(sys.argv[2], encoding="utf-8")) if len(sys.argv) > 2 else []
        print(json.dumps(deduplicar(novas, exist), ensure_ascii=False, indent=2))
    else:
        print(__doc__)
