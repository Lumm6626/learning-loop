#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI 出题器 v9 — 参数池(模板2) + AI选参(模板1,3) + sympy验证

LLM 统一走 opencode-go 网关（pi agent 同款）。
"""
import json, os, re, random
from sympy import symbols, solve, Rational, nsimplify

# 统一 provider（兼容包内导入和脚本直跑）
try:
    from .llm_provider import make_client, get_model, describe
except ImportError:
    from llm_provider import make_client, get_model, describe

def call_ai(prompt):
    """调 LLM。reasoning 模型可能把小 max_tokens 全花在思考上导致 content 为空，
    因此给足 token 并在为空时重试一次。"""
    client = make_client()
    model = get_model()

    def _once(max_tokens: int) -> str:
        r = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.7,
            max_tokens=max_tokens,
        )
        msg = r.choices[0].message
        return (msg.content or "").strip()

    content = _once(2048)
    if not content:
        content = _once(4096)
    return content

def clean_json(text):
    m = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', text, re.DOTALL)
    if m: return m.group(1)
    s = text.find('{'); e = text.rfind('}')
    if s != -1 and e != -1: return text[s:e+1]
    return None

# ===== 模板1: 多层括号展开 =====
def make_q1(params):
    n, b, c = params.get('n', 3), params.get('b', 5), params.get('c', 2)
    a = Rational(1, n)
    x = symbols('x')
    expr = a*(a*(a*(a*x - b) - b) - b) - c
    sol = solve(expr, x)
    ans = int(sol[0]) if sol and sol[0].is_Integer else None
    if ans is None: return None, None
    latex = f"$\\dfrac{{{1}}}{{{n}}}\\left\\{{\\dfrac{{{1}}}{{{n}}}\\left[\\dfrac{{{1}}}{{{n}}}\\left(\\dfrac{{{1}}}{{{n}}}x-{b}\\right)-{b}\\right]-{b}\\right\\}}={c}$"
    return latex, ans

# ===== 模板2: 分数系数去分母 (参数池) =====
POOL_Q2 = []
for p in range(1,6):
    for q in range(1,6):
        for r in range(1,6):
            for t in range(1,6):
                if len({p,q,r,t}) < 3: continue
                for xv in range(2,30):
                    num = 57*xv + 20*p + 15*q + 12*r + 10*t
                    if num > 0 and num % 60 == 0:
                        s = num // 60
                        if 2 <= s <= 12:
                            POOL_Q2.append((p,q,r,s,t,xv))
random.shuffle(POOL_Q2)

def make_q2(params):
    if params.get('_pool'):
        p,q,r,s,t,xv = random.choice(POOL_Q2)
        def fmt(v):
            return f"+{v}" if v > 0 else (str(v) if v < 0 else "")
        q_str = f"{fmt(q)}+x" if q > 0 else f"x{fmt(q)}"
        q_str = q_str.lstrip('+')  # 去掉开头的+
        latex = f"$\\dfrac{{1}}{{3}}(x{fmt(p)})+\\dfrac{{1}}{{4}}({q_str})+\\dfrac{{1}}{{5}}(x{fmt(r)})={s}-\\dfrac{{1}}{{6}}(x{fmt(t)})$"
        return latex, xv
    return None, None

# ===== 模板3: 大数字巧解 =====
def make_q3(params):
    n = params.get('n', 2020)
    d1 = params.get('d1', 97)
    d3 = params.get('d3', n - 3)
    c = n - d3
    x = symbols('x')
    expr = (x-n)/d1 + (x-1)/(n-1) + (c-x)/d3
    sol = solve(expr, x)
    ans = nsimplify(sol[0]) if sol else None
    if not ans or not ans.is_Integer: return None, None
    ans = int(ans)
    latex = f"$\\dfrac{{x-{n}}}{{{d1}}}+\\dfrac{{x-1}}{{{n-1}}}+\\dfrac{{{c}-x}}{{{d3}}}=0$"
    return latex, ans

# ===== 主流程 =====
def generate():
    random.seed()
    questions = []

    # 模板1: AI 选参
    print(f"  [多层括号展开] AI选参...", end=" ")
    prompt1 = '为多层括号题型选参数(n分母,b常数,c结果)。要求不低于原题难度。返回JSON: {"params":{"n":3,"b":5,"c":2}}'
    raw = call_ai(prompt1)
    js = clean_json(raw)
    try:
        p1 = json.loads(js).get("params", {})
    except:
        p1 = {}
    latex, ans = make_q1(p1)
    if latex and ans:
        questions.append({"id":1,"content":latex,"answer":f"x={ans}","target":"多层括号展开","steps":[]})
        print(f"x={ans} OK")
    else:
        latex, ans = make_q1({"n":3,"b":5,"c":2})
        questions.append({"id":1,"content":latex,"answer":f"x={ans}","target":"多层括号展开","steps":[]})
        print(f"AI参数无效，使用默认 x={ans}")

    # 模板2: 参数池抽取
    print(f"  [分数系数去分母] 参数池({len(POOL_Q2)}组)...", end=" ")
    picked = random.choice(POOL_Q2)
    latex, ans = make_q2({"_pool": True})
    questions.append({"id":2,"content":latex,"answer":f"x={ans}","target":"分数系数去分母","steps":[]})
    print(f"x={ans}  OK")

    # 模板3: AI 选参
    print(f"  [大数字巧解] AI选参...", end=" ")
    prompt3 = '为大数字巧解题选参数(n大数字,d1小质数,d3略小于n)。返回JSON: {"params":{"n":2025,"d1":101,"d3":2022}}'
    raw = call_ai(prompt3)
    js = clean_json(raw)
    try:
        p3 = json.loads(js).get("params", {})
    except:
        p3 = {}
    latex, ans = make_q3(p3)
    if latex and ans:
        questions.append({"id":3,"content":latex,"answer":f"x={ans}","target":"大数字巧解","steps":[]})
        print(f"x={ans} OK")
    else:
        latex, ans = make_q3({"n":2020,"d1":97,"d3":2017})
        questions.append({"id":3,"content":latex,"answer":f"x={ans}","target":"大数字巧解","steps":[]})
        print(f"AI参数无效，使用默认 x={ans}")

    return questions

if __name__ == "__main__":
    qs = generate()
    print(f"\n=== {len(qs)}道题 ===")
    for q in qs:
        print(f"\n第{q['id']}题 [{q['target']}]\n  {q['content']}\n  答案: {q['answer']} [sympy验证]")
