#!/usr/bin/env python3
"""Gera um CV de 1 página em PDF (ATS-friendly) a partir de uma especificação JSON.

Uso:
  gerar_cv.py spec.json saida.pdf [--modelo classico|moderno|compacto]
                                  [--texto saida.txt] [--perfil perfil.json]

spec = {                                    # formato antigo continua válido
  "subtitulo": "Atendimento ao Cliente · Turismo",
  "perfil": "texto curto",
  "experiencia": [{"cargo","empresa","datas","local","bullets":[...]}],
  "competencias": [{"rotulo","texto"}],
  "formacao": [{"curso","escola","datas","nota"}],
  "extra_titulo": "Liderança e Atividades",
  "extra": [{"titulo","datas","texto"}],
  "mostrar_github": false,
  # --- opcionais novos ---
  "modelo": "classico" | "moderno" | "compacto",   # se faltar, escolhe por "area"
  "area": "turismo" | "retalho" | "eventos" | "tech" | "outro",
  "projetos": [{"titulo","datas","texto"}],         # secção "Projetos"
  "premios": ["..."],                               # secção "Prémios e Competições"
  "ordem": ["perfil","experiencia","competencias","formacao","projetos","premios","extra"],
  "palavras_chave": ["..."]                         # vão para os metadados (keywords)
}
Nome e contactos vêm sempre do perfil.json (nunca da spec).

Garantias: 1 coluna, sem tabelas, texto selecionável, fontes TTF embebidas
(Unicode: acentos, "–", "·", "•"), metadados, ordem de leitura = ordem visual.
Se não couber em 1 página: reduz espaçamentos, depois letra (mín. 8.8 pt),
depois corta o último item da secção extra (e depois de projetos/prémios),
avisando em cada passo. Se mesmo assim não couber: "AVISO: passou de 1 página".
"""
import argparse
import copy
import json
import os
import sys

from fpdf import FPDF

AQUI = os.path.dirname(os.path.abspath(__file__))
FONTES = "/System/Library/Fonts/Supplemental/"
FONTE_MIN = 8.8
LIMITE_TEXTO = 2500

MODELO_POR_AREA = {
    "turismo": "moderno",
    "eventos": "moderno",
    "retalho": "classico",
    "tech": "compacto",
    "outro": "classico",
}

TITULOS = {
    "perfil": "Perfil",
    "experiencia": "Experiência Profissional",
    "competencias": "Competências",
    "formacao": "Formação Académica",
    "projetos": "Projetos",
    "premios": "Prémios e Competições",
    "extra": "Liderança e Atividades",
}
ORDEM_PADRAO = ["perfil", "experiencia", "competencias", "formacao",
                "projetos", "premios", "extra"]

# Cada modelo: cores + medidas base. "corpo" é o tamanho da letra do texto.
MODELOS = {
    "classico": dict(
        destaque=(31, 56, 100), cinza=(95, 95, 95), preto=(25, 25, 25),
        margem=16, topo=13, corpo=9.3, nome=20, sub=10.5, sec=10.5,
        gap_sec=2.4, gap_item=1.2, lh=1.5,
    ),
    "moderno": dict(
        destaque=(0, 98, 112), cinza=(90, 96, 102), preto=(28, 30, 33),
        margem=16, topo=0, corpo=9.3, nome=21, sub=10.5, sec=10.3,
        gap_sec=2.6, gap_item=1.3, lh=1.5,
    ),
    "compacto": dict(
        destaque=(45, 55, 72), cinza=(100, 100, 100), preto=(20, 20, 20),
        margem=12.5, topo=10, corpo=9.0, nome=17, sub=9.8, sec=9.6,
        gap_sec=1.6, gap_item=0.8, lh=1.45,
    ),
}


def carregar_perfil(caminho=None):
    caminho = caminho or os.path.join(AQUI, "perfil.json")
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)


def escolher_modelo(spec):
    m = spec.get("modelo")
    if m in MODELOS:
        return m
    return MODELO_POR_AREA.get(spec.get("area", ""), "classico")


def _nonempty(x):
    return x not in (None, "", [], {})


def secoes_presentes(spec):
    ordem = spec.get("ordem") or ORDEM_PADRAO
    ordem = [s for s in ordem if s in TITULOS] + [s for s in ORDEM_PADRAO if s not in ordem]
    return [s for s in ordem if _nonempty(spec.get(s))]


def titulo_secao(spec, chave):
    if chave == "extra":
        return spec.get("extra_titulo") or TITULOS["extra"]
    return TITULOS[chave]


def linha_contactos(perfil, spec, sep="  |  "):
    c = perfil["contactos"]
    # "localidade" (perfil novo, ex. "Sintra, Portugal"); perfis antigos só têm "local"
    partes = [c.get("telefone"), c.get("email"), c.get("localidade") or c.get("local"), c.get("linkedin")]
    if spec.get("mostrar_github") and c.get("github"):
        partes.append(c["github"])
    return sep.join(p for p in partes if p)


# --------------------------------------------------------------------------- PDF
class CV(FPDF):
    def __init__(self, modelo, escala):
        super().__init__(format="A4")
        self.m = dict(MODELOS[modelo])
        self.modelo = modelo
        e = escala  # {"esp": fator de espaçamento, "fonte": tamanho do corpo}
        self.esp = e["esp"]
        self.fs = e["fonte"]
        self.fk = self.fs / self.m["corpo"]  # escala dos restantes tamanhos
        self.lh = self.fs * 0.3528 * (self.m["lh"] - 0.2 * (1 - self.esp))  # altura de linha (mm)
        self.add_font("A", "", FONTES + "Arial.ttf")
        self.add_font("A", "B", FONTES + "Arial Bold.ttf")
        self.add_font("A", "I", FONTES + "Arial Italic.ttf")
        mg = self.m["margem"] - (1.5 if self.esp < 0.8 else 0)
        self.set_margins(mg, max(self.m["topo"] * (0.7 + 0.3 * self.esp), 0), mg)
        self.set_auto_page_break(True, 10 + 2 * self.esp)
        self.set_lang("pt-PT")

    # -- utilitários
    def cor(self, nome):
        self.set_text_color(*self.m[nome])

    def larg(self):
        return self.w - self.l_margin - self.r_margin

    def _contactos_numa_linha(self, perfil, spec, tam):
        """Escolhe separador e tamanho para a linha de contactos caber numa só linha."""
        for sep in ("  |  ", " | "):
            txt = linha_contactos(perfil, spec, sep=sep)
            t = tam
            while True:
                self.set_font("A", "", t)
                if self.get_string_width(txt) <= self.larg() - 0.5 or t <= 7.6:
                    break
                t = round(t - 0.2, 2)
            if self.get_string_width(txt) <= self.larg() - 0.5:
                return txt
        return txt

    # -- cabeçalho
    def cabecalho(self, perfil, spec):
        m = self.m
        contactos = linha_contactos(perfil, spec)
        if self.modelo == "moderno":
            # faixa de cor: calcular altura primeiro
            h_band = (10 + (6 if spec.get("subtitulo") else 0)) * (0.85 + 0.15 * self.esp) + 6
            self.set_fill_color(*m["destaque"])
            self.rect(0, 0, self.w, h_band, style="F")
            self.set_xy(self.l_margin, 5 * (0.8 + 0.2 * self.esp))
            self.set_font("A", "B", m["nome"] * self.fk)
            self.set_text_color(255, 255, 255)
            self.cell(0, 10 * (0.85 + 0.15 * self.esp), perfil["nome"], new_x="LMARGIN", new_y="NEXT", align="L")
            if spec.get("subtitulo"):
                self.set_font("A", "", m["sub"] * self.fk)
                self.set_text_color(214, 238, 240)
                self.cell(0, 6 * (0.85 + 0.15 * self.esp), spec["subtitulo"], new_x="LMARGIN", new_y="NEXT", align="L")
            self.set_y(h_band + 2.2 * self.esp)
            contactos = self._contactos_numa_linha(perfil, spec, 9 * self.fk)
            self.cor("cinza")
            self.multi_cell(0, 4.6 * self.fk, contactos, new_x="LMARGIN", new_y="NEXT", align="L")
            return
        self.set_font("A", "B", m["nome"] * self.fk)
        self.cor("destaque")
        self.cell(0, m["nome"] * 0.43 * self.fk, perfil["nome"], new_x="LMARGIN", new_y="NEXT", align="L")
        if spec.get("subtitulo"):
            self.set_font("A", "", m["sub"] * self.fk)
            self.cor("preto")
            self.cell(0, 5.4 * self.fk, spec["subtitulo"], new_x="LMARGIN", new_y="NEXT", align="L")
        contactos = self._contactos_numa_linha(perfil, spec, (8.6 if self.modelo == "compacto" else 9) * self.fk)
        self.cor("cinza")
        self.multi_cell(0, 4.4 * self.fk, contactos, new_x="LMARGIN", new_y="NEXT", align="L")

    # -- secção
    def secao(self, titulo):
        m = self.m
        self.ln(m["gap_sec"] * self.esp)
        self.set_font("A", "B", m["sec"] * self.fk)
        self.cor("destaque")
        h = 5.6 * self.fk
        if self.modelo == "moderno":
            y = self.get_y()
            self.set_fill_color(*m["destaque"])
            self.rect(self.l_margin, y + 1.1, 1.3, h - 2.2, style="F")
            self.set_x(self.l_margin + 3)
            self.cell(0, h, titulo.upper(), new_x="LMARGIN", new_y="NEXT", align="L")
            y = self.get_y()
            self.set_draw_color(205, 222, 225)
            self.set_line_width(0.25)
            self.line(self.l_margin, y, self.w - self.r_margin, y)
        else:
            self.cell(0, h, titulo.upper(), new_x="LMARGIN", new_y="NEXT", align="L")
            y = self.get_y()
            if self.modelo == "compacto":
                self.set_draw_color(170, 170, 170)
                self.set_line_width(0.2)
            else:
                self.set_draw_color(*m["destaque"])
                self.set_line_width(0.35)
            self.line(self.l_margin, y, self.w - self.r_margin, y)
        self.ln(1.4 * self.esp + 0.3)

    # -- linha título (texto à esquerda, datas à direita, na MESMA linha)
    def linha_titulo(self, titulo, datas="", sub=""):
        fs_t = (self.fs + 0.5)
        dw = 0
        if datas:
            self.set_font("A", "", self.fs - 0.3)
            dw = self.get_string_width(datas) + 3
        # evita deixar um título sozinho no fim da página (e a data na página errada)
        if self.get_y() + 2.2 * self.lh > self.page_break_trigger:
            self.add_page()
        y0 = self.get_y()
        rm = self.r_margin
        self.set_right_margin(rm + dw)
        h = self.lh * 1.02
        self.set_font("A", "B", fs_t)
        self.cor("preto")
        if self.modelo == "compacto" and sub:
            # numa só linha: Cargo · Empresa, Local
            self.write(h, titulo)
            self.set_font("A", "", self.fs)
            self.cor("cinza")
            self.write(h, "  ·  " + sub)
            self.ln(h)
            sub = ""
        else:
            self.multi_cell(0, h, titulo, new_x="LMARGIN", new_y="NEXT", align="L")
        y1 = self.get_y()
        self.set_right_margin(rm)
        if datas:
            self.set_xy(self.w - rm - dw, y0)
            self.set_font("A", "", self.fs - 0.3)
            self.cor("cinza")
            self.cell(dw, h, datas, align="R")
            self.set_xy(self.l_margin, y1)
        if sub:
            self.set_font("A", "I", self.fs - 0.2)
            self.cor("destaque" if self.modelo == "moderno" else "cinza")
            self.multi_cell(0, self.lh * 0.98, sub, new_x="LMARGIN", new_y="NEXT", align="L")

    def paragrafo(self, texto):
        self.set_font("A", "", self.fs + 0.1)
        self.cor("preto")
        self.multi_cell(0, self.lh * 1.02, texto, new_x="LMARGIN", new_y="NEXT", align="L")

    def bullets(self, itens, fim=True):
        self.set_font("A", "", self.fs)
        self.cor("preto")
        ind = 2.5 if self.modelo == "compacto" else 3
        for b in itens:
            self.set_x(self.l_margin + ind)
            self.cell(3.4, self.lh, "•")
            self.multi_cell(0, self.lh, b, new_x="LMARGIN", new_y="NEXT", align="L")
        if fim:
            self.ln(self.m["gap_item"] * self.esp)

    def rotulo_texto(self, rotulo, texto):
        h = self.lh * 1.02
        self.set_font("A", "B", self.fs)
        self.cor("preto")
        self.write(h, rotulo + ": ")
        self.set_font("A", "", self.fs)
        self.write(h, texto)
        self.ln(h + 0.35 * self.esp)


def _render(spec, perfil, modelo, escala, saida=None):
    pdf = CV(modelo, escala)
    nome = perfil["nome"]
    pdf.set_title(f"CV {nome}" + (f" – {spec['subtitulo']}" if spec.get("subtitulo") else ""))
    pdf.set_author(nome)
    pdf.set_subject(spec.get("subtitulo") or "Curriculum Vitae")
    kws = spec.get("palavras_chave") or []
    pdf.set_keywords(", ".join(["CV", nome] + list(kws)))
    pdf.set_creator("gerar_cv.py (fpdf2)")
    pdf.add_page()
    pdf.cabecalho(perfil, spec)

    for s in secoes_presentes(spec):
        pdf.secao(titulo_secao(spec, s))
        if s == "perfil":
            pdf.paragrafo(spec["perfil"])
        elif s == "experiencia":
            for e in spec["experiencia"]:
                sub = " · ".join(x for x in [e.get("empresa"), e.get("local")] if x)
                pdf.linha_titulo(e["cargo"], e.get("datas", ""), sub)
                pdf.bullets(e.get("bullets", []))
        elif s == "competencias":
            for c in spec["competencias"]:
                pdf.rotulo_texto(c["rotulo"], c["texto"])
        elif s == "formacao":
            for f in spec["formacao"]:
                pdf.linha_titulo(f["curso"], f.get("datas", ""), f.get("escola", ""))
                if f.get("nota"):
                    pdf.bullets([f["nota"]])
                else:
                    pdf.ln(0.8 * pdf.esp)
        elif s == "premios":
            pdf.bullets(spec["premios"])
        elif s in ("projetos", "extra"):
            for x in spec[s]:
                pdf.linha_titulo(x["titulo"], x.get("datas", ""))
                itens = x.get("bullets") or ([x["texto"]] if x.get("texto") else [])
                if itens:
                    pdf.bullets(itens)
                else:
                    pdf.ln(0.6 * pdf.esp)
    if saida:
        pdf.output(saida)
    return pdf.page_no()


def _escalas(modelo):
    base = MODELOS[modelo]["corpo"]
    out = [dict(esp=e, fonte=base) for e in (1.0, 0.85, 0.7, 0.55)]
    f = base - 0.2
    while f >= FONTE_MIN - 1e-6:
        out.append(dict(esp=0.55, fonte=round(f, 2)))
        f -= 0.2
    if out[-1]["fonte"] > FONTE_MIN:
        out.append(dict(esp=0.55, fonte=FONTE_MIN))
    return out


def _cortar_um(spec):
    """Corta o último item da secção extra; depois projetos; depois prémios."""
    for chave in ("extra", "projetos", "premios"):
        if spec.get(chave):
            item = spec[chave].pop()
            nome = item if isinstance(item, str) else item.get("titulo", "")
            return f"{titulo_secao(spec, chave)}: «{nome[:60]}»"
    return None


def gerar_detalhado(spec, saida, modelo=None, perfil=None, perfil_path=None):
    """Gera o PDF e devolve {paginas, modelo, fonte, espacamento, cortes, avisos, spec_final}."""
    perfil = perfil or carregar_perfil(perfil_path)
    spec_original = spec
    spec = copy.deepcopy(spec)
    modelo = modelo if modelo in MODELOS else escolher_modelo(spec)
    cortes, avisos = [], []
    while True:
        for esc in _escalas(modelo):
            if _render(spec, perfil, modelo, esc) == 1:
                paginas = _render(spec, perfil, modelo, esc, saida)
                if esc["esp"] < 1.0 or esc["fonte"] < MODELOS[modelo]["corpo"]:
                    avisos.append(f"AJUSTE: reduzido para letra {esc['fonte']} pt e espaçamento {esc['esp']:.2f}")
                for c in cortes:
                    avisos.append(f"AJUSTE: cortado {c}")
                return dict(paginas=paginas, modelo=modelo, fonte=esc["fonte"],
                            espacamento=esc["esp"], cortes=cortes, avisos=avisos,
                            spec_final=spec)
        corte = _cortar_um(spec)
        if corte is None:
            # nem cortando tudo cabe: repõe o conteúdo original (não perder nada à toa)
            spec = copy.deepcopy(spec_original)
            esc = _escalas(modelo)[-1]
            paginas = _render(spec, perfil, modelo, esc, saida)
            avisos.append("AVISO: passou de 1 página; encurtar bullets ou perfil "
                          "(nem com letra mínima e sem a secção extra cabia; nada foi cortado).")
            return dict(paginas=paginas, modelo=modelo, fonte=esc["fonte"],
                        espacamento=esc["esp"], cortes=cortes, avisos=avisos,
                        spec_final=spec)
        cortes.append(corte)


def gerar(spec, saida, modelo=None, perfil_path=None):
    """Compatível com a versão antiga: devolve o número de páginas."""
    return gerar_detalhado(spec, saida, modelo, perfil_path=perfil_path)["paginas"]


# --------------------------------------------------------------------- texto
def _texto_bruto(spec, perfil, max_bullets=None, com_extra_texto=True):
    L = [perfil["nome"].upper()]
    if spec.get("subtitulo"):
        L.append(spec["subtitulo"])
    L.append(linha_contactos(perfil, spec, sep=" | "))
    for s in secoes_presentes(spec):
        L += ["", titulo_secao(spec, s).upper()]
        if s == "perfil":
            L.append(spec["perfil"])
        elif s == "experiencia":
            for e in spec["experiencia"]:
                cab = e["cargo"] + " — " + " · ".join(x for x in [e.get("empresa"), e.get("local")] if x)
                if e.get("datas"):
                    cab += f" ({e['datas']})"
                L.append(cab)
                bl = e.get("bullets", [])
                if max_bullets is not None:
                    bl = bl[:max_bullets]
                L += ["- " + b for b in bl]
        elif s == "competencias":
            L += [f"{c['rotulo']}: {c['texto']}" for c in spec["competencias"]]
        elif s == "formacao":
            for f in spec["formacao"]:
                cab = f["curso"] + (f" — {f['escola']}" if f.get("escola") else "")
                if f.get("datas"):
                    cab += f" ({f['datas']})"
                L.append(cab)
                if f.get("nota") and com_extra_texto:
                    L.append("- " + f["nota"])
        elif s == "premios":
            L += ["- " + p for p in spec["premios"]]
        else:
            for x in spec[s]:
                L.append(x["titulo"] + (f" ({x['datas']})" if x.get("datas") else ""))
                itens = x.get("bullets") or ([x["texto"]] if x.get("texto") else [])
                if com_extra_texto:
                    L += ["- " + i for i in itens]
    return "\n".join(L).strip() + "\n"


def texto_cv(spec, perfil=None, perfil_path=None, limite=LIMITE_TEXTO):
    """Versão em texto simples (campo cvTexto). Encurta até caber em `limite` caracteres."""
    perfil = perfil or carregar_perfil(perfil_path)
    for mb, extra in ((None, True), (2, True), (2, False), (1, False), (0, False)):
        t = _texto_bruto(spec, perfil, mb, extra)
        if len(t) <= limite:
            return t
    return t[: limite - 1].rstrip() + "…"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Gera CV de 1 página (PDF) a partir de uma spec JSON.")
    ap.add_argument("spec")
    ap.add_argument("saida")
    ap.add_argument("--modelo", choices=list(MODELOS))
    ap.add_argument("--texto", help="escreve também a versão texto simples (cvTexto)")
    ap.add_argument("--perfil", help="caminho do perfil.json (por omissão, ao lado deste script)")
    a = ap.parse_args(argv)
    with open(a.spec, encoding="utf-8") as f:
        spec = json.load(f)
    perfil = carregar_perfil(a.perfil)
    r = gerar_detalhado(spec, a.saida, a.modelo, perfil=perfil)
    p = r["paginas"]
    print(f"OK {a.saida} ({p} página{'s' if p > 1 else ''}, modelo {r['modelo']}, letra {r['fonte']} pt)")
    for av in r["avisos"]:
        print(av)
    if a.texto:
        t = texto_cv(r["spec_final"], perfil)
        with open(a.texto, "w", encoding="utf-8") as f:
            f.write(t)
        print(f"TEXTO {a.texto} ({len(t)} caracteres)")
    return 0  # como na versão antiga: o sinal de erro é a linha "AVISO: passou de 1 página"


if __name__ == "__main__":
    sys.exit(main())
