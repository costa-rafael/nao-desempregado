#!/usr/bin/env python3
"""Testes do gerar_cv.py (precisa de fpdf2 2.9 + pypdf; pdfplumber opcional mas recomendado).

Extração: o pypdf junta as linhas quebradas sem espaço nos PDFs do fpdf2 (cada linha vem num
bloco q/BT..ET/Q), por isso as verificações com pypdf ignoram espaços em branco. Se o pdfplumber
(pdfminer, o tipo de leitor usado pela maioria dos ATS) estiver instalado, as mesmas verificações
são repetidas com o texto exato, incluindo espaços.

Correr:  <venv com pypdf>/bin/python test_cv.py   (ou python -m unittest test_cv)
"""
import glob
import json
import os
import re
import sys
import tempfile
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
MOTOR = os.path.join(os.path.dirname(AQUI), "motor")
PERFIL_EX = os.path.join(MOTOR, "exemplos", "perfil.exemplo.json")
sys.path.insert(0, MOTOR)
import gerar_cv  # noqa: E402
from pypdf import PdfReader  # noqa: E402
try:
    import pdfplumber  # noqa: E402
except ImportError:  # pragma: no cover
    pdfplumber = None

PERFIL = gerar_cv.carregar_perfil(PERFIL_EX)
SPECS_ANTIGAS = glob.glob(os.path.join(MOTOR, "cvs", "*", "spec_*.json"))


def _norm(s):
    return re.sub(r"\s+", " ", s).strip()


def _sem_esp(s):
    return re.sub(r"\s+", "", s)


def spec_curta():
    return {
        "subtitulo": "Operador de Loja · Fim de semana",
        "perfil": "Estudante no Escola Exemplo, com experiência em caixa e atendimento.",
        "experiencia": [{"cargo": "Operador de Loja", "empresa": "Loja Exemplo", "datas": "Jan 2025 – Jun 2025",
                          "local": "Presencial",
                          "bullets": ["Gestão de pedidos, pagamentos (caixa/POS) e reclamações com rapidez e simpatia."]}],
        "competencias": [{"rotulo": "Idiomas", "texto": "Português (nativo), Inglês (B2)"}],
        "formacao": [{"curso": "Licenciatura em Tecnologias Digitais e Segurança de Informação",
                      "escola": "Escola Exemplo", "datas": "Set 2024 – Presente", "nota": ""}],
    }


def spec_acentos():
    s = spec_curta()
    s["subtitulo"] = "Receção · Animação – Informação ao Visitante"
    s["perfil"] = ("Atenção ao detalhe, comunicação em português e inglês; ação rápida em situações "
                   "de pressão. Disponível ao fim de semana e feriados – 1.º e 2.º turno.")
    s["extra_titulo"] = "Liderança e Atividades"
    s["extra"] = [{"titulo": "Membro da Direção · Associação de Estudantes da Escola Exemplo",
                   "datas": "2026 – 2027", "texto": "Organização do Dia da Saúde Mental."}]
    return s


def spec_longa():
    exps = []
    for e in PERFIL["experiencia"]:
        exps.append({"cargo": e["cargo"], "empresa": e["empresa"], "datas": e["datas"],
                     "local": e["local"], "bullets": list(e["factos"][:3])})
    chaves = ["atendimento", "operacional", "informatica", "seguranca", "idiomas"]
    comp = [{"rotulo": k.capitalize(), "texto": PERFIL["competencias"][k]} for k in chaves]
    return {
        "subtitulo": "Suporte Informático · Segurança de Informação",
        "mostrar_github": True,
        "perfil": PERFIL["pontos_fortes_por_area"]["tech"] + " " + PERFIL["disponibilidade"],
        "experiencia": exps,
        "competencias": comp,
        "formacao": [dict(curso=f["curso"], escola=f["escola"], datas=f["datas"], nota=f.get("nota", ""))
                     for f in PERFIL["formacao"]],
        "projetos": [{"titulo": p["titulo"], "datas": "", "texto": p["factos"][0]} for p in PERFIL.get("projetos", [])],
        "premios": list(PERFIL["premios"]),
        "extra_titulo": "Liderança e Atividades",
        "extra": [{"titulo": l["titulo"], "datas": l["datas"], "texto": l["facto"]} for l in PERFIL["lideranca"]],
    }


def spec_impossivel():
    s = spec_curta()
    s["perfil"] = "Texto de teste muito comprido. " * 400
    return s


class TestCV(unittest.TestCase):
    tmp = tempfile.mkdtemp(prefix="cvtest-")

    def _gera(self, spec, modelo, nome):
        out = os.path.join(self.tmp, f"{nome}_{modelo}.pdf")
        r = gerar_cv.gerar_detalhado(spec, out, modelo, perfil=PERFIL)
        r["_saida"] = out
        rd = PdfReader(out)
        txt = "\n".join(p.extract_text() for p in rd.pages)
        return r, rd, txt

    def _verifica_texto(self, final, f, n):
        self.assertIn(f("Nome Apelido"), n)
        self.assertIn(f(PERFIL["contactos"]["email"]), n)
        self.assertIn(f(PERFIL["contactos"]["telefone"]), n)
        # títulos de secção presentes e pela ordem certa (= sem colunas/tabelas)
        titulos = [f(gerar_cv.titulo_secao(final, s).upper()) for s in gerar_cv.secoes_presentes(final)]
        pos = [n.find(t) for t in titulos]
        self.assertTrue(all(p >= 0 for p in pos), f"títulos em falta: {titulos} {pos}")
        self.assertEqual(pos, sorted(pos), f"ordem dos títulos errada: {titulos}")
        self.assertLess(n.find(f("Nome Apelido")), pos[0])
        # experiências pela ordem da spec; cada bullet extraído inteiro e seguido (uma só coluna)
        cargos = [n.find(f(e["cargo"])) for e in final.get("experiencia", [])]
        self.assertTrue(all(c >= 0 for c in cargos))
        self.assertEqual(cargos, sorted(cargos))
        for e in final.get("experiencia", []):
            for b in e.get("bullets", []):
                self.assertIn(f(b), n, f"bullet partido/fora de ordem: {b[:50]}")
        if final.get("subtitulo"):
            self.assertIn(f(final["subtitulo"]), n)
        # acentos e pontuação Unicode preservados
        for s in ("EXPERIÊNCIA", "FORMAÇÃO ACADÉMICA", "–", "·", "•"):
            self.assertIn(f(s), n)

    def _verifica(self, spec, modelo, nome):
        r, rd, txt = self._gera(spec, modelo, nome)
        self.assertEqual(len(rd.pages), 1, f"{nome}/{modelo}: {len(rd.pages)} páginas")
        self.assertEqual(r["paginas"], 1)
        self.assertGreaterEqual(r["fonte"], gerar_cv.FONTE_MIN)
        textos = [("pypdf", _sem_esp, _sem_esp(txt))]
        if pdfplumber:
            with pdfplumber.open(r["_saida"]) as pl:
                textos.append(("pdfplumber", _norm, _norm(pl.pages[0].extract_text())))
        for leitor, f, n in textos:
            with self.subTest(leitor=leitor):
                self._verifica_texto(r["spec_final"], f, n)
        n = textos[-1][2]
        # metadados e fontes embebidas
        md = rd.metadata
        self.assertEqual(md.get("/Author"), "Nome Apelido")
        self.assertTrue(md.get("/Title", "").startswith("CV Nome Apelido"))
        self.assertTrue(md.get("/Subject"))
        self.assertIn("Nome Apelido", md.get("/Keywords", ""))
        fontes = rd.pages[0]["/Resources"]["/Font"]
        for f in fontes.values():
            f = f.get_object()
            desc = f["/DescendantFonts"][0].get_object()["/FontDescriptor"].get_object()
            self.assertIn("/FontFile2", desc, "fonte não embebida")
            self.assertIn("/ToUnicode", f)
        # texto simples
        t = gerar_cv.texto_cv(r["spec_final"], PERFIL)
        self.assertLessEqual(len(t), gerar_cv.LIMITE_TEXTO)
        self.assertIn("NOME APELIDO", t)
        self.assertIn(PERFIL["contactos"]["email"], t)
        return r, n

    def test_curta(self):
        for m in gerar_cv.MODELOS:
            with self.subTest(modelo=m):
                r, _ = self._verifica(spec_curta(), m, "curta")
                self.assertEqual(r["cortes"], [])
                self.assertEqual(r["fonte"], gerar_cv.MODELOS[m]["corpo"])

    def test_acentos(self):
        for m in gerar_cv.MODELOS:
            with self.subTest(modelo=m):
                _, n = self._verifica(spec_acentos(), m, "acentos")
                for s in ("Receção", "Animação", "Informação", "atenção", "ação", "1.º", "Direção",
                          "Saúde", "português", "feriados – 1.º"):
                    self.assertIn(s.lower(), n.lower(), s)

    def test_longa_reduz_e_avisa(self):
        for m in gerar_cv.MODELOS:
            with self.subTest(modelo=m):
                r, _ = self._verifica(spec_longa(), m, "longa")
                self.assertTrue(r["avisos"], "spec longa devia gerar avisos de ajuste")
                self.assertTrue(all(a.startswith("AJUSTE") for a in r["avisos"]))

    def test_impossivel_avisa_duas_paginas(self):
        out = os.path.join(self.tmp, "impossivel.pdf")
        r = gerar_cv.gerar_detalhado(spec_impossivel(), out, "classico", perfil=PERFIL)
        self.assertGreater(r["paginas"], 1)
        self.assertTrue(any(a.startswith("AVISO: passou de 1 página") for a in r["avisos"]))

    def test_escolha_automatica(self):
        for area, esperado in [("turismo", "moderno"), ("eventos", "moderno"), ("retalho", "classico"),
                               ("tech", "compacto"), ("outro", "classico"), ("", "classico")]:
            self.assertEqual(gerar_cv.escolher_modelo({"area": area}), esperado)
        self.assertEqual(gerar_cv.escolher_modelo({"area": "tech", "modelo": "moderno"}), "moderno")

    def test_specs_antigas_retrocompativeis(self):
        if not SPECS_ANTIGAS:
            self.skipTest("sem specs locais em motor/cvs")
        for p in SPECS_ANTIGAS:
            spec = json.load(open(p, encoding="utf-8"))
            for m in gerar_cv.MODELOS:
                with self.subTest(spec=os.path.basename(p), modelo=m):
                    self._verifica(spec, m, os.path.basename(p)[:-5])

    def test_contactos_uma_linha(self):
        """A linha de contactos (com a localidade e, em tech, o GitHub) cabe numa só linha."""
        self.assertEqual(PERFIL["contactos"].get("localidade"), "Sintra, Portugal")
        for m in gerar_cv.MODELOS:
            for gh in (False, True):
                with self.subTest(modelo=m, github=gh):
                    spec = spec_curta(); spec["mostrar_github"] = gh
                    linha = gerar_cv.linha_contactos(PERFIL, spec)
                    self.assertIn("Sintra, Portugal", linha)
                    out = os.path.join(self.tmp, f"cont_{m}_{gh}.pdf")
                    gerar_cv.gerar_detalhado(spec, out, m, perfil=PERFIL)
                    if pdfplumber:
                        with pdfplumber.open(out) as pdf:
                            linhas = (pdf.pages[0].extract_text() or "").splitlines()
                        tel = [l for l in linhas if PERFIL["contactos"]["telefone"] in l]
                        self.assertTrue(tel, "linha de contactos não encontrada")
                        self.assertIn("linkedin.com", tel[0], "contactos partidos em 2 linhas")
                        if gh:
                            self.assertIn("github.com", tel[0], "contactos partidos em 2 linhas")

    def test_cli_texto(self):
        sp = os.path.join(self.tmp, "s.json")
        json.dump(spec_acentos(), open(sp, "w", encoding="utf-8"), ensure_ascii=False)
        pdf, txt = os.path.join(self.tmp, "cli.pdf"), os.path.join(self.tmp, "cli.txt")
        rc = gerar_cv.main([sp, pdf, "--texto", txt, "--perfil", PERFIL_EX])
        self.assertEqual(rc, 0)
        t = open(txt, encoding="utf-8").read()
        self.assertIn("Receção", t)
        self.assertIn("EXPERIÊNCIA PROFISSIONAL", t)


if __name__ == "__main__":
    unittest.main(verbosity=2)
