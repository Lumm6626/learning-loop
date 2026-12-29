# -*- coding: utf-8 -*-
"""
错题本 · 看板 UI（手机 + PC 自适应）
==========================================================
本文件只放页面模板（PAGE 字符串），由 scripts/dashboard_server.py import 后挂到 "/"。

流程（与后台/文件存储一一对应）：
  唯一图源： 02_错题文件/<日期>/截图/   （错题截图 or 带红框的整页图，自动判断）
  ① 收图  → 手机收图 / 本机上传 / 导入文件夹 / 根目录散图一键移入
  ② 识别  → quick_mistakes 统一识别 → 错题集_*.docx / 错题数据_*.docx+json
  ③ 审核  → 看题目、改 JSON、按 JSON 重建、标记已审核
  ④ 完成  → 文件卡 + 项目信息
出题 / 批改不在默认流程里（脚本与接口保留，需要时手动跑）。
"""

PAGE = r"""
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#0e1014">
<title>错题本 · 学习闭环</title>
<script>
/* 主题：按时间自动切（06:00–18:00 浅色 / 其余深色）；可在页面右上角手动覆盖 */
(function () {
  try {
    var m = localStorage.getItem('ll_theme') || 'auto';
    var h = new Date().getHours();
    var t = (m === 'light' || m === 'dark') ? m : ((h >= 6 && h < 18) ? 'light' : 'dark');
    document.documentElement.dataset.theme = t;
  } catch (e) { document.documentElement.dataset.theme = 'dark'; }
})();
</script>
<style>
:root{
  --bg:#0e1014; --card:#151821; --card2:#11151c; --line:#232833; --line2:#1c2230;
  --txt:#e9edf3; --mut:#9aa5b5; --dim:#7c8798;
  --green:#4ade80; --cyan:#22d3ee; --red:#f87171; --amber:#fbbf24; --blue:#8ec5f0;
  /* 语义色：深色（默认） */
  --page:#07090c; --side:#0b0e13; --sheet:#12161d; --log:#0b0f14;
  --input:#0e1218; --icn:#11161f; --hover:#141922; --hover2:#1a1f29; --hover3:#1b2129;
  --shell-line:#151a22; --line3:#1d222c; --card-hover-border:#2e3a4d;
  --amber-border:#5c4713; --amber-card:#1a1508; --amber-bg:#33280f; --amber-txt:#fcd34d; --amber-txt2:#fbbf24;
  --ok-bg:#123024; --ok-border:#1f5b37; --ok-txt:#6ee7a0; --ok-txt2:#7ee2a4; --ok-txt3:#7fbfa2;
  --on-bg:#16221d; --on-border:#25603f; --green-txt:#8ef0bd;
  --blue-bg:#12243a; --blue-bg2:#1b2a3a; --blue-border:#1e3a5f; --blue-hover:#17314d;
  --blue-txt:#8ec5f0; --blue-txt2:#a7c7e8;
  --red-bg:#2a1416; --red-border:#5a2229; --red-txt:#fca5a5; --red-txt-soft:#f0a3a3;
  --chip-bg:#1b2230; --chip-txt:#93a0b1;
  --txt-strong:#e3e8f0; --txt2:#cbd5e1; --txt2b:#c3cbd8; --txt3:#cfd6e0; --txt4:#b9c2d0;
  --mut2:#a8b3c2; --mut2b:#a2adbc; --dim2:#7f8c9e; --dim3:#6b7787;
  --dot-off:#3a4150; --dot-off2:#4b5563; --disabled-bg:#1b2430; --disabled-txt:#4d5968;
  --toast-bg:#16281f; --focus:#2f6e4f; --seg-done:#2f9e6a;
}
/* 浅色主题（06:00–18:00 自动切到这套） */
html[data-theme="light"]{
  --bg:#f5f7fa; --card:#ffffff; --card2:#f1f4f9; --line:#dbe1ea; --line2:#e7ebf2;
  --txt:#1b2330; --mut:#57647a; --dim:#5f6b7e;
  --green:#16a34a; --cyan:#0891b2; --red:#dc2626; --amber:#b45309; --blue:#1a66ad;
  --page:#e9eef4; --side:#ffffff; --sheet:#ffffff; --log:#ffffff;
  --input:#f7f9fc; --icn:#eef2f8; --hover:#eef2f8; --hover2:#eef2f8; --hover3:#e6ecf4;
  --shell-line:#d8dfe9; --line3:#e2e8f0; --card-hover-border:#b9c6d6;
  --amber-border:#e6c98a; --amber-card:#fdf8ea; --amber-bg:#fdf1d6; --amber-txt:#8a5d00; --amber-txt2:#8a5d00;
  --ok-bg:#dff4e7; --ok-border:#a8dcc0; --ok-txt:#0b6437; --ok-txt2:#0e6a3c; --ok-txt3:#146c42;
  --on-bg:#e4f6ec; --on-border:#9ad4b4; --green-txt:#0b6437;
  --blue-bg:#e4f0fd; --blue-bg2:#e4f0fd; --blue-border:#b7d3ef; --blue-hover:#d4e6fa;
  --blue-txt:#1a66ad; --blue-txt2:#1a66ad;
  --red-bg:#fdeaea; --red-border:#efb4ae; --red-txt:#b3261e; --red-txt-soft:#b3322b;
  --chip-bg:#eef2f7; --chip-txt:#5d6a7c;
  --txt-strong:#141b26; --txt2:#2c3646; --txt2b:#2c3646; --txt3:#374357; --txt4:#3d4a5c;
  --mut2:#4a5768; --mut2b:#4a5768; --dim2:#5f6b7e; --dim3:#5f6b7e;
  --dot-off:#c3ccd9; --dot-off2:#c3ccd9; --disabled-bg:#e8ecf3; --disabled-txt:#9aa6b6;
  --toast-bg:#e6f7ee; --focus:#3f9b6a; --seg-done:#16a34a;
}
html[data-theme="light"] body{background:var(--page)}
*{margin:0;padding:0;box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{background:var(--page);color:var(--txt);overscroll-behavior-y:none;
  font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','HarmonyOS Sans SC','Microsoft YaHei',sans-serif;
  -webkit-font-smoothing:antialiased}
button{font-family:inherit}
input,select,textarea{font-family:inherit}

/* ================= 外壳 ================= */
.shell{display:flex;height:100dvh;max-width:460px;margin:0 auto;background:var(--bg);position:relative}
.mainwrap{flex:1;display:flex;flex-direction:column;min-width:0;position:relative}
.sidemask{position:fixed;inset:0;background:rgba(2,4,7,.6);z-index:44;display:none}
.shell.sideopen .sidemask{display:block}

/* 侧边栏（手机上是从左滑出的抽屉） */
.side{position:fixed;top:0;bottom:0;left:0;width:276px;z-index:46;background:var(--side);
  border-right:1px solid var(--line);padding:16px 14px;display:flex;flex-direction:column;gap:12px;
  transform:translateX(-103%);transition:transform .26s cubic-bezier(.2,.85,.25,1);
  overflow-y:auto;scrollbar-width:none}
.side::-webkit-scrollbar{display:none}
.shell.sideopen .side{transform:none;box-shadow:24px 0 60px rgba(0,0,0,.55)}
.brand{display:flex;align-items:center;gap:10px;padding:2px 2px 4px}
.brand .logo{width:34px;height:34px;border-radius:11px;display:flex;align-items:center;justify-content:center;
  background:linear-gradient(135deg,#4ade80,#22d3ee);color:#06140d;font-size:17px;font-weight:800;flex:none}
.brand .bn{font-size:15px;font-weight:800;letter-spacing:.3px}
.brand .bs{font-size:10.5px;color:var(--mut);margin-top:2px}
.brand .close{margin-left:auto;width:42px;height:42px;border-radius:12px;border:1px solid var(--line);
  background:none;color:var(--mut);font-size:14px;cursor:pointer;flex:none}
.side-sec{display:flex;flex-direction:column;gap:2px}
.side-h{font-size:10.5px;color:var(--dim);letter-spacing:.6px;padding:6px 8px 4px}
.fbtn{display:flex;align-items:center;gap:9px;width:100%;padding:11px 10px;border-radius:11px;border:none;
  background:none;color:var(--txt4);font-size:13px;cursor:pointer;text-align:left;min-height:44px}
.fbtn:hover{background:var(--hover)}
.fbtn.on{background:var(--on-bg);color:var(--green-txt);font-weight:700}
.fbtn .fdot{width:8px;height:8px;border-radius:50%;flex:none;background:var(--dot-off2)}
.fbtn .fc{margin-left:auto;font-size:11px;color:var(--dim);font-variant-numeric:tabular-nums}
.side-foot{margin-top:auto;display:flex;flex-direction:column;gap:6px;padding:10px 4px 2px;
  border-top:1px solid var(--line2)}
.side-act{display:flex;align-items:center;gap:8px;padding:10px 8px;border-radius:10px;border:none;
  background:none;color:var(--mut2);font-size:12.5px;cursor:pointer;text-align:left;min-height:44px}
.side-act:hover{background:var(--hover);color:var(--txt)}
.side-act.danger{color:var(--red-txt-soft)}
.side-stat{font-size:11px;color:var(--dim);display:flex;align-items:center;gap:7px;padding:4px 8px}

/* ================= 顶栏 ================= */
.appbar{display:flex;align-items:center;gap:10px;padding:10px 14px 4px;flex:none}
.iconbtn{width:42px;height:42px;border-radius:12px;border:1px solid var(--line);background:var(--card);
  color:var(--txt);font-size:18px;line-height:1;display:flex;align-items:center;justify-content:center;
  cursor:pointer;transition:.15s;flex:none}
.iconbtn:active{transform:scale(.94);background:var(--hover3)}
.iconbtn.hide{display:none}
.titles{flex:1;min-width:0}
.titles .t{font-size:16px;font-weight:700;letter-spacing:.2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.titles .s{font-size:11px;color:var(--mut);margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.dot{width:8px;height:8px;border-radius:50%;background:var(--dot-off);flex:none}
.dot.ok{background:#34d399;box-shadow:0 0 0 4px rgba(52,211,153,.14)}

/* ================= 步骤条 ================= */
.stepper{display:flex;padding:10px 14px 12px;flex:none}
.stepper.hide{display:none}
.stepper .st{flex:1;display:flex;flex-direction:column;align-items:center;gap:5px;position:relative;
  font-size:10.5px;color:var(--dim);transition:.2s}
.stepper .st::before{content:'';position:absolute;top:12px;right:50%;width:100%;height:2px;
  background:var(--line);z-index:0;transition:.25s}
.stepper .st:first-child::before{display:none}
.stepper .st .bub{position:relative;z-index:1;width:26px;height:26px;border-radius:50%;
  background:var(--card);border:1.5px solid var(--line);display:flex;align-items:center;justify-content:center;
  font-size:11px;font-weight:700;color:var(--dim);transition:.28s cubic-bezier(.2,.9,.3,1.4)}
.stepper .st.on{color:var(--green-txt);font-weight:700}
.stepper .st.on .bub{border-color:transparent;color:#08150e;
  background:linear-gradient(135deg,#4ade80,#22d3ee);box-shadow:0 0 0 5px rgba(74,222,128,.15)}
.stepper .st.done{color:var(--ok-txt3)}
.stepper .st.done .bub{background:var(--ok-bg);border-color:var(--ok-border);color:var(--ok-txt)}
.stepper .st.done::before,.stepper .st.on::before{background:var(--ok-border)}

/* ================= 主体 ================= */
main{flex:1;overflow-y:auto;overflow-x:hidden;padding:2px 14px 26px;-webkit-overflow-scrolling:touch;
  scrollbar-width:none}
main::-webkit-scrollbar{display:none}
.screen{display:none}
.screen.active{display:block;animation:slidein .26s cubic-bezier(.2,.85,.25,1)}
@keyframes slidein{from{opacity:0;transform:translateX(14px)}to{opacity:1;transform:none}}

/* ================= 通用 ================= */
.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:14px;margin-bottom:12px}
.sechead{display:flex;align-items:baseline;gap:8px;margin:14px 2px 9px}
.sechead:first-child{margin-top:2px}
.sechead .h{font-size:12.5px;font-weight:700;color:var(--txt2)}
.sechead .r{margin-left:auto;font-size:11px;color:var(--mut)}
.btn{display:flex;align-items:center;justify-content:center;gap:7px;width:100%;padding:14px 16px;
  min-height:48px;border-radius:14px;border:1px solid var(--line);background:var(--card);color:var(--txt);
  font-size:14px;font-weight:600;cursor:pointer;transition:transform .12s,filter .15s,background .15s}
.btn:hover{background:var(--hover2)}
.btn:active{transform:scale(.985)}
.btn.primary{border:none;background:linear-gradient(135deg,#4ade80,#22d3ee);color:#06140d;font-weight:800;
  font-size:15px;letter-spacing:.3px;box-shadow:0 8px 24px -10px rgba(74,222,128,.6)}
.btn.primary:hover{filter:brightness(1.06)}
.btn.primary:disabled{background:var(--disabled-bg);color:var(--disabled-txt);box-shadow:none;cursor:not-allowed}
.btn.small{padding:10px 14px;min-height:44px;font-size:13px;border-radius:12px}
.btn.text{background:none;border:none;color:var(--mut);font-size:12.5px;font-weight:500;padding:12px;min-height:44px}
.btn.text:hover{color:var(--txt2);background:none}
.btn.text u{text-decoration:underline;text-underline-offset:2px}
.btnrow{display:flex;gap:8px;flex-wrap:wrap}
.btnrow .btn{flex:1;width:auto}
.btnrow.tight .btn{min-height:44px;padding:10px 12px;font-size:12.5px}

.hint{font-size:11.5px;color:var(--mut);line-height:1.6;margin-top:8px}
.hint b{color:var(--txt2b)}
.warnbox{font-size:12px;color:var(--amber-txt);line-height:1.7;margin-top:8px}

.bar{height:5px;border-radius:3px;background:var(--line2);overflow:hidden}
.bar i{display:block;height:100%;width:0;border-radius:3px;
  background:linear-gradient(90deg,#4ade80,#22d3ee);transition:width .2s linear}
.bar.warn i{background:linear-gradient(90deg,var(--amber-txt2),#f59e0b)}
.bar.err i{background:var(--red)}

.chip{display:inline-flex;align-items:center;gap:4px;font-size:10.5px;padding:2.5px 8px;border-radius:20px;
  background:var(--chip-bg);color:var(--chip-txt);width:fit-content;white-space:nowrap}
.chip.ok{background:var(--ok-bg);color:var(--ok-txt)}
.chip.run{background:var(--blue-bg);color:var(--blue-txt)}
.chip.err{background:var(--red-bg);color:var(--red-txt)}
.chip.warn{background:var(--amber-bg);color:var(--amber-txt)}

.overview{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:14px;margin-bottom:12px}
.ovtop{display:flex;align-items:baseline;gap:8px;margin-bottom:9px}
.ovtop .n{font-size:20px;font-weight:800;color:var(--green-txt)}
.ovtop .l{font-size:12px;color:var(--mut)}
.ovtop .r{margin-left:auto;font-size:11.5px;color:var(--mut)}
.spin{width:12px;height:12px;border-radius:50%;border:2px solid rgba(142,197,240,.25);
  border-top-color:var(--blue-txt);display:inline-block;animation:sp .7s linear infinite;flex:none}
@keyframes sp{to{transform:rotate(360deg)}}

/* ================= 项目管理 ================= */
.pstats{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-bottom:4px}
.pstat{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:11px 10px}
.pstat b{display:block;font-size:19px;font-weight:800;line-height:1.15;font-variant-numeric:tabular-nums}
.pstat span{font-size:10.5px;color:var(--mut);display:block;margin-top:3px;white-space:nowrap}
.pstat.a b{color:var(--green-txt)} .pstat.b b{color:var(--amber-txt)} .pstat.c b{color:var(--blue-txt)} .pstat.d b{color:var(--txt)}

.pfilters{margin:12px 0 2px}
.frow{display:flex;flex-wrap:wrap;gap:7px;padding:0 0 8px;scrollbar-width:none}
.frow::-webkit-scrollbar{display:none}
.fchip{flex:none;padding:8px 11px;border-radius:99px;border:1px solid var(--line);background:var(--card);
  color:var(--mut2);font-size:11.5px;cursor:pointer;white-space:nowrap;display:flex;align-items:center;gap:5px;min-height:38px}
.fchip.on{background:var(--on-bg);border-color:var(--on-border);color:var(--green-txt);font-weight:700}
.fchip .fdot{width:7px;height:7px;border-radius:50%}
.pfbar{display:flex;align-items:center;gap:8px;background:var(--blue-bg);border:1px solid var(--blue-border);
  border-radius:11px;padding:9px 12px;font-size:12px;color:var(--blue-txt2);margin:10px 0 0}
.pfbar button{margin-left:auto;background:none;border:none;color:var(--blue-txt);font-size:12px;font-weight:700;
  cursor:pointer;padding:6px 4px;min-height:36px}

.pgroup{margin-top:6px}
.pgtitle{font-size:11.5px;color:var(--mut);margin:14px 2px 8px;display:flex;align-items:center;gap:8px}
.pgtitle::after{content:'';flex:1;height:1px;background:var(--line2)}
.pgrid{display:grid;grid-template-columns:1fr;gap:11px}
.pcard{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:13px;
  cursor:pointer;transition:.16s;display:flex;flex-direction:column;gap:9px}
.pcard:hover{border-color:var(--card-hover-border);transform:translateY(-1px)}
.pcard:active{transform:scale(.995)}
.pc-top{display:flex;align-items:center;gap:8px}
.subj{font-size:11px;font-weight:700;padding:3px 9px;border-radius:7px;flex:none}
.pc-date{font-size:11.5px;color:var(--mut)}
.pc-badge{margin-left:auto;font-size:10.5px;padding:3px 9px;border-radius:20px;font-weight:700;flex:none}
.pc-name{font-size:14.5px;font-weight:700;color:var(--txt);display:flex;align-items:center;gap:8px}
.pc-name span{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pc-more{flex:none;width:34px;height:34px;border-radius:10px;border:1px solid var(--line);background:none;
  color:var(--dim);font-size:15px;line-height:1;cursor:pointer}
.pc-more:hover{background:var(--hover3);color:var(--mut)}
.segs{display:flex;gap:6px}
.segx{flex:1;min-width:0}
.segx i{display:block;height:4px;border-radius:3px;background:var(--line2);transition:.3s}
.segx span{display:block;font-size:10.5px;color:var(--mut);margin-top:5px;white-space:nowrap}
.segx.done i{background:var(--seg-done)}
.segx.done span{color:var(--ok-txt3)}
.segx.cur i{background:linear-gradient(90deg,#4ade80,#22d3ee)}
.segx.cur span{color:var(--green-txt);font-weight:700}
.pc-foot{display:flex;align-items:center;gap:10px;margin-top:1px}
.pc-meta{font-size:11.5px;color:var(--mut);flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pc-go{flex:none;padding:10px 15px;min-height:44px;border-radius:12px;border:1px solid var(--blue-border);background:var(--blue-bg);
  color:var(--blue-txt);font-size:12.5px;font-weight:700;cursor:pointer}
.pc-go:hover{background:var(--blue-hover)}
.pc-go.done{background:var(--card2);border-color:var(--line);color:var(--mut2)}
.empty{background:var(--card);border:1px dashed var(--line);border-radius:16px;padding:30px 16px;
  text-align:center;color:var(--mut);font-size:12.5px;line-height:1.8}

/* ================= 收图 / 图片列表 ================= */
.item{display:flex;gap:11px;background:var(--card);border:1px solid var(--line);border-radius:14px;
  padding:10px;margin-bottom:9px;animation:in .22s ease-out}
@keyframes in{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
.imeta{flex:1;min-width:0;display:flex;flex-direction:column;justify-content:center;gap:5px}
.iname{font-size:12px;color:var(--txt2b);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.iconbox{width:42px;height:42px;border-radius:11px;background:var(--icn);border:1px solid var(--line);
  display:flex;align-items:center;justify-content:center;font-size:18px;flex:none}
.qrbox{display:flex;gap:14px;align-items:center;margin-top:12px}
.qrbox img{width:132px;height:132px;border-radius:10px;background:#fff;padding:6px;flex:none}
.qrbox .qt{font-size:11.5px;color:var(--mut);line-height:1.8;word-break:break-all}
.qrbox .qt b{color:var(--green-txt)}
.svc{display:flex;align-items:center;gap:10px}
.svc .txt{flex:1;min-width:0}
.svc .t1{font-size:13.5px;font-weight:700;color:var(--txt-strong)}
.svc .t2{font-size:11.5px;color:var(--mut);margin-top:2px;word-break:break-all}

/* ================= 审核题目卡 ================= */
.qcard{background:var(--card);border:1px solid var(--line);border-radius:15px;padding:13px;margin-bottom:10px;
  animation:in .22s ease-out}
.qhead{display:flex;align-items:center;gap:8px;margin-bottom:9px;flex-wrap:wrap}
.qnum{font-size:11px;font-weight:700;padding:3px 8px;border-radius:7px;background:var(--blue-bg2);color:var(--blue-txt);flex:none}
.qsrc{font-size:10.5px;color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:150px}
.qtext{font-size:13.5px;line-height:1.78;color:var(--txt-strong);white-space:pre-wrap;word-break:break-word}
.answers{display:grid;grid-template-columns:repeat(auto-fit,minmax(148px,1fr));gap:8px;margin-top:10px}
.ans{background:var(--card2);border:1px solid var(--line3);border-radius:10px;padding:8px 10px;min-width:0}
.ans .k{font-size:10.5px;color:var(--mut)}
.ans .v{font-size:12.5px;font-weight:600;margin-top:3px;line-height:1.5;white-space:pre-wrap;word-break:break-word}
.ans.wrong .v{color:var(--red-txt)}
.ans.right .v{color:var(--ok-txt2)}
.more{display:none;margin-top:10px;padding-top:10px;border-top:1px dashed var(--line);font-size:12.5px;
  line-height:1.8;color:var(--mut2)}
.qcard.open .more{display:block}
.more .row{margin-bottom:6px}
.more .row b{color:var(--dim2);font-weight:600;font-size:11px;display:block;margin-bottom:2px}
.more ol{padding-left:18px}
.more ol li{margin-bottom:2px}
.qacts{display:flex;gap:8px;margin-top:12px}
.qacts button{flex:1;padding:12px 0;min-height:44px;border-radius:11px;border:1px solid var(--line);
  background:var(--card2);color:var(--mut2b);font-size:12.5px;cursor:pointer;font-weight:600}
.qacts button:hover{background:var(--hover3)}
.qacts button.open-btn{color:var(--blue-txt);border-color:var(--blue-border)}

/* ================= 完成页 ================= */
.donehero{text-align:center;padding:22px 16px 18px}
.donecheck{width:64px;height:64px;border-radius:50%;margin:0 auto 14px;display:flex;align-items:center;
  justify-content:center;font-size:30px;background:linear-gradient(135deg,#4ade80,#22d3ee);color:#06140d;
  box-shadow:0 10px 32px -8px rgba(74,222,128,.65);animation:pop .45s cubic-bezier(.2,1.4,.4,1)}
@keyframes pop{from{transform:scale(.4);opacity:0}to{transform:scale(1);opacity:1}}
.donehero h2{font-size:19px;font-weight:800}
.donehero p{font-size:12px;color:var(--mut);margin-top:6px}
.fcard{display:flex;align-items:center;gap:12px;background:var(--card);border:1px solid var(--line);
  border-radius:14px;padding:12px;margin-bottom:10px}
.fcard .fic{width:38px;height:46px;border-radius:8px;background:linear-gradient(150deg,#1b3a5c,#0f2137);
  border:1px solid var(--blue-border);display:flex;align-items:center;justify-content:center;font-size:16px;flex:none}
.fcard .fn{font-size:12.5px;color:var(--txt-strong);font-weight:600;word-break:break-all}
.fcard .fs{font-size:11px;color:var(--mut);margin-top:3px}
.fcard .fa{margin-left:auto;flex:none}
.fcard .fa button{padding:11px 16px;min-height:44px;border-radius:11px;font-size:12.5px;font-weight:700;
  cursor:pointer;border:1px solid var(--blue-border);background:var(--blue-bg);color:var(--blue-txt)}
.fcard .fa button:hover{background:var(--blue-hover)}
.irow{display:flex;gap:12px;padding:9px 0;border-bottom:1px solid var(--line2);font-size:12.5px}
.irow:last-child{border-bottom:none}
.irow .ik{color:var(--mut);width:74px;flex:none}
.irow .iv{color:var(--txt3);flex:1;min-width:0;word-break:break-all}

/* ================= 日志抽屉 ================= */
.logpanel{position:absolute;left:0;right:0;bottom:0;background:var(--log);border-top:1px solid var(--line);
  z-index:30;display:none;flex-direction:column;max-height:46%}
.logpanel.on{display:flex}
.loghead{display:flex;align-items:center;gap:9px;padding:10px 14px;border-bottom:1px solid var(--line2);flex:none}
.loghead .t{flex:1;min-width:0;font-size:12.5px;color:var(--txt2);font-weight:600;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.logbody{padding:10px 14px 14px;overflow-y:auto;font-family:ui-monospace,Consolas,monospace;
  font-size:11px;line-height:1.7;color:var(--mut);white-space:pre-wrap;word-break:break-word}
.logbody .ok{color:var(--ok-txt)}
.logbody .err{color:var(--red-txt)}
.jobnote{background:var(--log);border:1px solid var(--line);border-radius:12px;padding:10px 12px;
  font-family:ui-monospace,Consolas,monospace;font-size:11px;line-height:1.7;color:var(--mut);
  white-space:pre-wrap;word-break:break-word;max-height:150px;overflow-y:auto;margin-top:10px}

/* ================= 底部 dock ================= */
.dock{flex:none;padding:10px 14px calc(env(safe-area-inset-bottom) + 14px);
  background:var(--bg);border-top:1px solid var(--line2)}
.dock.hide{display:none}
.dock-inner{display:flex;flex-direction:column;gap:8px}
.dock .sub{display:flex;gap:8px}
.dock .sub .btn{flex:1}
.dock-note{font-size:11px;color:var(--mut);text-align:center}

/* ================= 弹层 ================= */
.sheet{position:absolute;inset:0;display:none;z-index:60}
.sheet.on{display:block}
.sheet .mask{position:absolute;inset:0;background:rgba(3,5,8,.66);backdrop-filter:blur(2px);animation:fade .2s}
@keyframes fade{from{opacity:0}to{opacity:1}}
.sheet .panel{position:absolute;left:0;right:0;bottom:0;background:var(--sheet);border-top:1px solid var(--line);
  border-radius:20px 20px 0 0;padding:14px 16px calc(env(safe-area-inset-bottom) + 16px);
  max-height:86%;display:flex;flex-direction:column;animation:up .28s cubic-bezier(.2,.9,.25,1);
  max-width:540px;margin:0 auto}
@keyframes up{from{transform:translateY(100%)}to{transform:none}}
.sheet .ph{display:flex;align-items:center;gap:8px;margin-bottom:12px;flex:none}
.sheet .ph .t{font-size:14px;font-weight:700}
.sheet .ph .x{margin-left:auto;width:42px;height:42px;border-radius:12px;border:1px solid var(--line);
  background:none;color:var(--mut);font-size:15px;cursor:pointer}
.sheet .body{overflow-y:auto;flex:1;padding-bottom:6px}
.sheet .foot{display:flex;gap:8px;margin-top:10px;flex:none}
.sheet .foot .btn{flex:1}
.field{margin-bottom:11px}
.field label{display:block;font-size:11px;color:var(--mut);margin-bottom:5px}
.field input,.field select,.field textarea{width:100%;background:var(--input);border:1px solid var(--line);
  border-radius:10px;color:var(--txt);font-size:13px;padding:11px;line-height:1.6;min-height:44px}
.field input:focus,.field select:focus,.field textarea:focus{outline:none;border-color:var(--focus)}
.pickrow{display:flex;flex-wrap:wrap;gap:8px}
.pickrole{padding:10px 14px;border-radius:11px;border:1px solid var(--line);background:var(--card2);
  color:var(--mut2);font-size:12.5px;cursor:pointer;min-height:44px}
.pickrole.on{background:var(--on-bg);border-color:var(--on-border);color:var(--green-txt);font-weight:700}
.mdtext{font-size:12.5px;line-height:1.85;color:var(--txt2b);white-space:pre-wrap;word-break:break-word;
  font-family:ui-monospace,Consolas,monospace}

/* ================= toast ================= */
.toast{position:absolute;left:50%;top:62px;transform:translate(-50%,-12px);background:var(--toast-bg);
  border:1px solid var(--ok-border);color:var(--ok-txt2);font-size:12.5px;font-weight:600;padding:10px 16px;border-radius:999px;
  opacity:0;transition:.24s;pointer-events:none;z-index:80;max-width:88%;text-align:center}
.toast.on{opacity:1;transform:translate(-50%,0)}
.toast.bad{background:var(--red-bg);border-color:var(--red-border);color:var(--red-txt)}

/* ================= 平板：居中单列 ================= */
@media(min-width:560px) and (max-width:959px){
  body{display:flex;justify-content:center}
  .shell{max-width:460px}
}

/* ================= PC（≥960px） ================= */
@media(min-width:960px){
  body{display:block;background:var(--page)}
  .shell{max-width:1200px;height:100vh;border-left:1px solid var(--shell-line);border-right:1px solid var(--shell-line)}
  .side{position:static;transform:none;width:252px;flex:none;box-shadow:none;
    background:var(--side);padding:18px 14px}
  .sidemask{display:none!important}
  .menubtn{display:none!important}
  .brand .close{display:none}
  main{padding:6px 24px 30px}
  main > .screen{max-width:920px;margin:0 auto}
  .appbar{padding:14px 24px 6px}
  .stepper{padding:12px 24px 14px;max-width:920px;width:100%;margin:0 auto}
  .pgrid{grid-template-columns:repeat(2,minmax(0,1fr));gap:13px}
  .pfilters{display:none}
  .pstats{grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}
  .pstat{padding:14px 16px}
  .pfbar{max-width:920px}
  .qacts{justify-content:flex-start}
  .qacts button{flex:0 0 auto;min-width:110px;padding-left:20px;padding-right:20px}
  .dock{padding:12px 24px 20px}
  .dock-inner{flex-direction:row;justify-content:flex-end;align-items:center;flex-wrap:wrap;gap:10px;
    max-width:920px;margin:0 auto}
  .dock-inner .btn{width:auto;min-width:210px;padding-left:26px;padding-right:26px}
  .dock-inner .btn.text{min-width:0}
  .dock-inner .sub{flex:0 0 auto}
  .dock-inner .sub .btn{min-width:170px}
  .dock-note{width:100%;text-align:right}
  .sheet .panel{border-radius:20px;bottom:40px;max-width:560px;border:1px solid var(--line)}
  .answers{grid-template-columns:repeat(auto-fit,minmax(210px,1fr))}
  .pc-name{font-size:15px}
  .toast{top:70px}
  .logpanel{left:252px;max-height:42%}
}
</style>
</head>
<body>
<div class="shell" id="shell">

  <!-- ============ 侧边栏 ============ -->
  <aside class="side" id="side">
    <div class="brand">
      <div class="logo">✓</div>
      <div>
        <div class="bn">错题本</div>
        <div class="bs" id="sideNow">加载中…</div>
      </div>
      <button class="close" onclick="closeSide()">✕</button>
    </div>

    <button class="btn primary" style="min-height:44px;font-size:13.5px" onclick="closeSide();newProject()">＋ 新建错题项目</button>

    <div class="side-sec">
      <div class="side-h">手机扫码上传</div>
      <div class="side-stat"><span class="dot" id="sideDot"></span><span id="sideSvc">检测中…</span></div>
      <button class="side-act" id="sideSvcBtn" onclick="toggleCollect()">▶ 启动上传服务</button>
    </div>

    <div class="side-sec">
      <div class="side-h">学科</div>
      <div id="sideSubj"></div>
    </div>
    <div class="side-sec">
      <div class="side-h">项目状态</div>
      <div id="sideState"></div>
    </div>

    <div class="side-foot">
      <button class="side-act" onclick="showArchive()">📊 学习档案</button>
      <button class="side-act" onclick="showRepeat()">♻️ 重复错题</button>
      <button class="side-act" onclick="manualRefresh()">🔄 刷新数据</button>
      <button class="side-act danger" onclick="quitApp()">⏻ 退出看板</button>
    </div>
  </aside>
  <div class="sidemask" onclick="closeSide()"></div>

  <div class="mainwrap">
    <!-- 顶栏 -->
    <header class="appbar">
      <button class="iconbtn menubtn" id="menuBtn" onclick="openSide()">☰</button>
      <button class="iconbtn hide" id="backBtn" onclick="back()">‹</button>
      <div class="titles">
        <div class="t" id="scrTitle">错题项目</div>
        <div class="s" id="scrSub">加载中…</div>
      </div>
      <button class="iconbtn" id="themeBtn" onclick="toggleTheme()" title="主题：自动（按时间）">🌙</button>
      <button class="iconbtn" onclick="manualRefresh()" title="刷新">⟳</button>
    </header>

    <!-- 步骤条 -->
    <nav class="stepper hide" id="stepper">
      <div class="st" data-i="0"><div class="bub">1</div><span>上传</span></div>
      <div class="st" data-i="1"><div class="bub">2</div><span>识别</span></div>
      <div class="st" data-i="2"><div class="bub">3</div><span>审核</span></div>
      <div class="st" data-i="3"><div class="bub">4</div><span>完成</span></div>
    </nav>

    <main id="main">
      <!-- 项目管理 -->
      <section class="screen active" id="scr-projects">
        <div class="pstats" id="pStats"></div>
        <div class="pfilters" id="pfilters">
          <div class="frow" id="fSubject"></div>
          <div class="frow" id="fState"></div>
        </div>
        <div class="pfbar" id="pfbar" style="display:none"></div>
        <div id="projectGroups"></div>
      </section>

      <section class="screen" id="scr-collect"></section>
      <section class="screen" id="scr-identify"></section>
      <section class="screen" id="scr-review"></section>
      <section class="screen" id="scr-done"></section>
    </main>

    <footer class="dock" id="dock"><div class="dock-inner" id="dockInner"></div></footer>

    <!-- 日志抽屉 -->
    <div class="logpanel" id="logpanel">
      <div class="loghead">
        <span class="t" id="logTitle"></span>
        <span class="chip run" id="logState"><span class="spin"></span>运行中</span>
        <button class="iconbtn" style="width:34px;height:34px;font-size:14px" onclick="hideLog()">✕</button>
      </div>
      <div class="logbody" id="logBody"></div>
    </div>

    <!-- 弹层 -->
    <div class="sheet" id="sheet">
      <div class="mask" onclick="closeSheet()"></div>
      <div class="panel">
        <div class="ph">
          <span class="t" id="sheetTitle"></span>
          <button class="x" onclick="closeSheet()">✕</button>
        </div>
        <div class="body" id="sheetBody"></div>
        <div class="foot" id="sheetFoot"></div>
      </div>
    </div>

    <div class="toast" id="toast"></div>
  </div>
</div>

<script>
'use strict';
/* =====================================================================
   错题本看板（真实接口版）
   流程：① 上传图片 → ② 识别 → ③ 审核 → 完成   （图源 = 02_错题文件/<日期>/截图/）
   接口：/api/status、/api/project/<date>、/api/run/<action>、
         /api/collect/<action>、/api/import_upload、/api/import_folder、
         /api/job/<id>、/api/archive、/api/repeat_report
   ===================================================================== */

const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const sleep = ms => new Promise(r => setTimeout(r, ms));
const buzz = ms => { try { navigator.vibrate && navigator.vibrate(ms); } catch (e) {} };

/* ---------- 小工具 ---------- */
function pad(n){ return n < 10 ? '0' + n : String(n); }
function todayStr(){ const d = new Date(); return d.getFullYear() + '-' + pad(d.getMonth()+1) + '-' + pad(d.getDate()); }
function parseDate(s){ const p = String(s).split('-').map(Number); return new Date(p[0], p[1]-1, p[2]); }
function fmtDate(s){
  const p = String(s).split('-');
  const wd = ['周日','周一','周二','周三','周四','周五','周六'][parseDate(s).getDay()] || '';
  return `${Number(p[1])}月${Number(p[2])}日 ${wd}`;
}
function compactDate(s){ return String(s).slice(5).replace('-', ''); }
function daysAgo(s){ return Math.round((parseDate(todayStr()) - parseDate(s)) / 86400000); }
function fmtBytes(n){ n = Number(n||0); if (n < 1024) return n + ' B'; if (n < 1048576) return Math.round(n/1024) + ' KB'; return (n/1048576).toFixed(1) + ' MB'; }

/* 把常见的 LaTeX 写法转成能直接读的文本（不引外部库） */
function pretty(s) {
  let t = String(s == null ? '' : s);
  t = t.replace(/\\begin\{[^}]*\}(\{[^}]*\})?/g, ' ')
       .replace(/\\end\{[^}]*\}/g, ' ')
       .replace(/\\\\/g, '；');
  t = t.replace(/\\(?:left|right|displaystyle|limits|nolimits)/g, '')
       .replace(/\\[,;!]/g, ' ')
       .replace(/\\(?:quad|qquad)/g, ' ')
       .replace(/\\(?:text|mathrm|mathbf|mathit|mbox|operatorname)\{([^{}]*)\}/g, '$1')
       .replace(/\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}/g, '($1)/($2)')
       .replace(/\\sqrt\s*\{([^{}]*)\}/g, '√($1)')
       .replace(/\\sqrt\s*(\d+)/g, '√$1')
       .replace(/\^\s*\{\s*\\circ\s*\}|\^\\circ|\\circ/g, '°');
  const map = {
    '\\times': '×', '\\div': '÷', '\\cdot': '·', '\\leq': '≤', '\\le': '≤',
    '\\geq': '≥', '\\ge': '≥', '\\neq': '≠', '\\ne': '≠', '\\pm': '±', '\\mp': '∓',
    '\\approx': '≈', '\\equiv': '≡', '\\sim': '∼', '\\simeq': '≃', '\\cong': '≅',
    '\\propto': '∝', '\\angle': '∠', '\\triangle': '△', '\\parallel': '∥', '\\perp': '⊥',
    '\\because': '∵', '\\therefore': '∴', '\\in': '∈', '\\notin': '∉', '\\subset': '⊂',
    '\\supset': '⊃', '\\cup': '∪', '\\cap': '∩', '\\emptyset': '∅', '\\varnothing': '∅',
    '\\Rightarrow': '⟹', '\\Leftarrow': '⟸', '\\Leftrightarrow': '⟺', '\\to': '→',
    '\\infty': '∞', '\\alpha': 'α', '\\beta': 'β', '\\gamma': 'γ', '\\theta': 'θ',
    '\\pi': 'π', '\\Delta': 'Δ', '\\lambda': 'λ', '\\mu': 'μ', '\\sigma': 'σ',
    '\\sum': '∑', '\\prod': '∏', '\\int': '∫', '\\cdots': '…', '\\ldots': '…',
    '\\dots': '…', '\\vdots': '⋮', '\\prime': '′', '\\degree': '°',
    '\\langle': '⟨', '\\rangle': '⟩', '\\mid': '|', '\\vert': '|', '\\lvert': '|',
    '\\rvert': '|', '\\Box': '□', '\\square': '□', '\\odot': '⊙', '\\star': '⋆',
    '\\{': '{', '\\}': '}', '\\%': '%', '\\$': '$', '\\&': '&', '\\#': '#',
  };
  t = t.replace(/\\([a-zA-Z]+)/g, (m, w) => map[m] || w);
  t = t.replace(/\\/g, '');
  t = t.replace(/\^\s*\{\s*2\s*\}|\^2/g, '²').replace(/\^\s*\{\s*3\s*\}|\^3/g, '³')
       .replace(/\^\s*\{\s*4\s*\}|\^4/g, '⁴');
  t = t.replace(/_\s*\{\s*1\s*\}|_1/g, '₁').replace(/_\s*\{\s*2\s*\}|_2/g, '₂')
       .replace(/_\s*\{\s*3\s*\}|_3/g, '₃');
  t = t.replace(/\$/g, '');
  t = t.replace(/[ \t]+([，。；：、）])/g, '$1');
  return t.replace(/[ \t]{2,}/g, ' ');
}

/* 学科颜色（按名字散列到调色板） */
function isLight(){ return document.documentElement.dataset.theme === 'light'; }
const PALETTE = {
  dark: [
    ['#8ec5f0', '#1b2a3a'], ['#6ee7a0', '#123024'], ['#c4b5fd', '#241f3a'],
    ['#fcd34d', '#33280f'], ['#f9a8d4', '#35192a'], ['#7dd3fc', '#10303f'],
    ['#fdba74', '#3a2410'],
  ],
  light: [
    ['#1a66ad', '#e4f0fd'], ['#0f7a44', '#dff4e7'], ['#6b46c1', '#efe7fb'],
    ['#8a5d00', '#fdf1d6'], ['#b0246b', '#fbe3ef'], ['#0b6e8a', '#e0f4fb'],
    ['#a04a12', '#fdeadd'],
  ],
};
function subjectColor(name){
  const pal = isLight() ? PALETTE.light : PALETTE.dark;
  const s = String(name || '未标注');
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) % 9973;
  return pal[h % pal.length];
}

/* 状态（后端 _project_state 的 key）：标签固定，颜色分深浅两套 */
const STATES = {
  dark: {
    todo:     { label: '未开始', c: '#a8b3c2', bg: '#1b2230' },
    identify: { label: '待识别', c: '#8ec5f0', bg: '#12243a' },
    review:   { label: '待审核', c: '#fcd34d', bg: '#33280f' },
    done:     { label: '已完成', c: '#6ee7a0', bg: '#123024' },
  },
  light: {
    todo:     { label: '未开始', c: '#4a5768', bg: '#e8ecf3' },
    identify: { label: '待识别', c: '#1a66ad', bg: '#e4f0fd' },
    review:   { label: '待审核', c: '#8a5d00', bg: '#fdf1d6' },
    done:     { label: '已完成', c: '#0f7a44', bg: '#dff4e7' },
  },
};
function stateMeta(k){
  const set = isLight() ? STATES.light : STATES.dark;
  return set[k] || set.todo;
}
const STATE_ORDER = ['todo', 'identify', 'review', 'done'];
const SUBJECT_PRESETS = ['数学', '英语', '物理', '化学', '语文', '生物', '历史', '地理', '道法'];

/* ---------- 接口 ---------- */
const A = {
  async get(url){ const r = await fetch(url, { cache: 'no-store' }); return r.json(); },
  async post(url, body){
    const r = await fetch(url, { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {}) });
    let d = null;
    try { d = await r.json(); } catch (e) { d = { error: 'HTTP ' + r.status }; }
    return d;
  },
  status(){ return A.get('/api/status'); },
  project(date){ return A.get('/api/project/' + encodeURIComponent(date)); },
  job(id){ return A.get('/api/job/' + encodeURIComponent(id)); },
  archive(){ return A.get('/api/archive'); },
  repeatReport(){ return A.get('/api/repeat_report'); },
};

/* ---------- 全局状态 ---------- */
const S = {
  screen: 'projects',
  stack: ['projects'],
  status: null,        // /api/status
  cur: null,           // /api/project/<date>
  filterSubject: '全部',
  filterState: '全部',
  job: null,           // {id, title, lines, running, rc}
  uploadPct: null,
  qrOpen: false,
  timers: {},
};

/* =====================================================================
   拉数据 + 轮询
   ===================================================================== */
async function loadStatus(silent) {
  try {
    const d = await A.status();
    S.status = d;
    renderSide();
    if (S.screen === 'projects') renderProjects();
    if (S.cur && ['collect', 'identify', 'done'].includes(S.screen)) refreshCur(true);
  } catch (e) {
    if (!silent) toast('读取状态失败：' + e.message, true);
  }
}

async function refreshCur(quiet) {
  if (!S.cur) return;
  try {
    const d = await A.project(S.cur.date);
    if (!S.cur || !d || d.date !== S.cur.date) return;
    const sig = curSig(d);
    S.cur = d;
    if (sig !== S.curSig) {          // 只在数据真的变了才重绘
      S.curSig = sig;
      renderWizard();
    }
  } catch (e) { /* 忽略单次失败 */ }
}

function curSig(d) {
  const im = d.images || {};
  return [d.state, d.reviewed_at || '', (d.mistakes && d.mistakes.count) || 0,
          (d.mistakes && d.mistakes.json) || '', im.total, im.done, im.failed, im.pending, im.running,
          (im.items || []).map(x => x.state + (x.mode || '')).join(','),
          (d.strays || []).length].join('|');
}

function startPoll() {
  clearInterval(S.timers.status);
  S.timers.status = setInterval(() => {
    if (document.hidden) return;
    if (S.screen === 'projects') loadStatus(true);
    else if (S.cur) refreshCur(true);      // 任何步骤都查：直接往文件夹丢的新图也能被看到
  }, 3000);
}

/* =====================================================================
   项目管理页
   ===================================================================== */
function projects(){ return (S.status && S.status.projects) || []; }
function summary(){ return (S.status && S.status.summary) || {}; }

function allSubjects() {
  const set = new Set();
  projects().forEach(p => set.add(p.subject || '未标注'));
  return Array.from(set);
}

function bucketOf(p) {
  const d = daysAgo(p.date);
  if (d <= 0) return { k: 'today', l: '今天' };
  if (d <= 7) return { k: 'week', l: '近 7 天' };
  return { k: 'old', l: '更早' };
}

function filteredProjects() {
  return projects().filter(p => {
    const subj = p.subject || '未标注';
    if (S.filterSubject !== '全部' && subj !== S.filterSubject) return false;
    if (S.filterState !== '全部' && p.state !== S.filterState) return false;
    return true;
  });
}

function renderStats() {
  const list = filteredProjects();
  const active = S.filterSubject !== '全部' || S.filterState !== '全部';
  const review = list.filter(p => p.state === 'review').length;
  const done7 = list.filter(p => p.state === 'done' && daysAgo(p.date) <= 7).length;
  const totalQ = list.reduce((a, p) => a + (p.mistakes || 0), 0);
  $('#pStats').innerHTML = `
    <div class="pstat a"><b>${list.length}</b><span>${active ? '筛选结果' : '项目总数'}</span></div>
    <div class="pstat b"><b>${review}</b><span>待审核</span></div>
    <div class="pstat c"><b>${done7}</b><span>本周已完成</span></div>
    <div class="pstat d"><b>${totalQ}</b><span>累计错题</span></div>`;
}

function subjectCounts() {
  const base = projects().filter(p => S.filterState === '全部' || p.state === S.filterState);
  const m = { '全部': base.length };
  allSubjects().forEach(s => { m[s] = base.filter(p => (p.subject || '未标注') === s).length; });
  return m;
}
function stateCounts() {
  const base = projects().filter(p => S.filterSubject === '全部' || (p.subject || '未标注') === S.filterSubject);
  const m = { '全部': base.length };
  STATE_ORDER.forEach(k => { m[k] = base.filter(p => p.state === k).length; });
  return m;
}

function renderSide() {
  if (!S.status) return;
  $('#sideNow').textContent = summary().now ? ('更新于 ' + String(summary().now).slice(11)) : '学习闭环';
  const running = !!summary().collect_running;
  const dot = $('#sideDot'), svc = $('#sideSvc'), btn = $('#sideSvcBtn');
  dot.className = 'dot' + (running ? ' ok' : '');
  svc.textContent = running ? ('运行中 · ' + (summary().collect_url || '已启动')) : '未启动';
  btn.textContent = running ? '⏹ 停止上传服务' : '▶ 启动上传服务';

  const sc = subjectCounts();
  $('#sideSubj').innerHTML = ['全部', ...allSubjects()].map(k => {
    const col = k === '全部' ? 'var(--dot-off2)' : subjectColor(k)[0];
    return `<button class="fbtn ${S.filterSubject === k ? 'on' : ''}" onclick="setFilter('subject','${esc(k)}')">
      <span class="fdot" style="background:${col}"></span>${esc(k)}
      <span class="fc">${sc[k] || 0}</span></button>`;
  }).join('');

  const stc = stateCounts();
  $('#sideState').innerHTML = ['全部', ...STATE_ORDER].map(k => {
    const col = k === '全部' ? 'var(--dot-off2)' : stateMeta(k).c;
    return `<button class="fbtn ${S.filterState === k ? 'on' : ''}" onclick="setFilter('state','${k}')">
      <span class="fdot" style="background:${col}"></span>${k === '全部' ? '全部' : stateMeta(k).label}
      <span class="fc">${stc[k] || 0}</span></button>`;
  }).join('');
}

function renderMobileFilters() {
  const sc = subjectCounts();
  $('#fSubject').innerHTML = ['全部', ...allSubjects()].map(k => `
    <button class="fchip ${S.filterSubject === k ? 'on' : ''}" onclick="setFilter('subject','${esc(k)}')">
      ${k === '全部' ? '' : `<span class="fdot" style="background:${subjectColor(k)[0]}"></span>`}${esc(k)} ${sc[k] || 0}
    </button>`).join('');
  const stc = stateCounts();
  $('#fState').innerHTML = ['全部', ...STATE_ORDER].map(k => `
    <button class="fchip ${S.filterState === k ? 'on' : ''}" onclick="setFilter('state','${k}')">
      ${k === '全部' ? '全部' : stateMeta(k).label} ${stc[k] || 0}</button>`).join('');
}

function renderFilterBar() {
  const bar = $('#pfbar');
  const active = S.filterSubject !== '全部' || S.filterState !== '全部';
  if (!active) { bar.style.display = 'none'; bar.innerHTML = ''; return; }
  bar.style.display = 'flex';
  bar.innerHTML = `<span>已筛选：${S.filterSubject !== '全部' ? esc(S.filterSubject) : '全部学科'} ·
    ${S.filterState !== '全部' ? stateMeta(S.filterState).label : '全部状态'} · ${filteredProjects().length} 个项目</span>
    <button onclick="clearFilters()">✕ 清除</button>`;
}

function setFilter(kind, val) {
  if (kind === 'subject') S.filterSubject = val; else S.filterState = val;
  renderProjects();
  buzz(8);
}
function clearFilters() {
  S.filterSubject = '全部'; S.filterState = '全部';
  renderProjects();
}

function segDefs(p) {
  const arr = [
    { l: '上传', on: (p.collected || 0) > 0 },
    { l: '识别', on: (p.mistakes || 0) > 0 },
    { l: '审核', on: !!p.reviewed_at },
  ];
  let curSet = false;
  arr.forEach(s => {
    if (s.on) { s.cls = 'done'; return; }
    if (!curSet) { s.cls = 'cur'; curSet = true; } else s.cls = '';
  });
  return arr;
}

function cardHTML(p) {
  const st = stateMeta(p.state);
  const [c, bg] = subjectColor(p.subject);
  const segs = segDefs(p);
  const goLabel = { todo: '上传图片', identify: '去识别', review: '去审核', done: '查看结果' }[p.state] || '打开';
  const meta = [
    p.collected ? `${p.collected} 张图` : '还没传图',
    p.mistakes ? `${p.mistakes} 道错题` : '',
    p.quick_pending ? `${p.quick_pending} 张待识别` : '',
    p.quick_failed ? `${p.quick_failed} 张失败` : '',
    p.strays ? `根目录 ${p.strays} 张待处理` : '',
  ].filter(Boolean).join(' · ');
  const name = p.name || '错题整理';
  return `<div class="pcard" onclick="openProject('${p.date}')">
    <div class="pc-top">
      <span class="subj" style="color:${c};background:${bg}">${esc(p.subject || '未标注')}</span>
      <span class="pc-date">${fmtDate(p.date)}</span>
      <span class="pc-badge" style="color:${st.c};background:${st.bg}">${esc(p.state_label || st.label)}</span>
    </div>
    <div class="pc-name">
      <span>${esc(name)}</span>
      <button class="pc-more" title="项目设置" onclick="event.stopPropagation();projectMenu('${p.date}')">⋯</button>
    </div>
    <div class="segs">
      ${segs.map(s => `<div class="segx ${s.cls}"><i></i><span>${s.l}</span></div>`).join('')}
    </div>
      <div class="pc-foot">
      <span class="pc-meta">${esc(meta)}</span>
      <button class="pc-go ${p.state === 'done' ? 'done' : ''}"
        onclick="event.stopPropagation();openProject('${p.date}')">${goLabel} →</button>
    </div>
  </div>`;
}

function renderProjects() {
  renderFilterBar();
  renderMobileFilters();
  renderStats();
  if (S.screen === 'projects') {
    const l0 = filteredProjects();
    const active = S.filterSubject !== '全部' || S.filterState !== '全部';
    $('#scrSub').textContent = active
      ? `筛选：${S.filterSubject !== '全部' ? S.filterSubject : '全部学科'} · ${S.filterState !== '全部' ? stateMeta(S.filterState).label : '全部状态'} · ${l0.length} 个项目`
      : `共 ${projects().length} 个项目 · ${fmtDate(todayStr())}`;
  }

  const list = filteredProjects();
  const box = $('#projectGroups');
  let html = '';
  if (!list.length) {
    html = `<div class="empty" style="margin-top:14px">
      ${projects().length ? '这个筛选条件下没有项目' : '还没有任何错题项目'}<br>
      <button class="btn small primary" style="margin:14px auto 0" onclick="newProject()">＋ 新建错题项目</button>
    </div>`;
  } else {
    const buckets = [ { k: 'today', l: '今天' }, { k: 'week', l: '近 7 天' }, { k: 'old', l: '更早' } ];
    html = buckets.map(b => {
      const arr = list.filter(p => bucketOf(p).k === b.k);
      if (!arr.length) return '';
      return `<div class="pgroup">
        <div class="pgtitle">${b.l} · ${arr.length} 个项目</div>
        <div class="pgrid">${arr.map(cardHTML).join('')}</div>
      </div>`;
    }).join('');
  }
  box.innerHTML = html;
}

/* =====================================================================
   导航
   ===================================================================== */
const SCREEN_META = {
  projects: { title: '错题项目', step: -1 },
  collect:  { title: '① 上传图片', step: 0 },
  identify: { title: '② 识别错题', step: 1 },
  review:   { title: '③ 审核错题', step: 2 },
  done:     { title: '④ 完成', step: 3 },
};

function go(name, noPush) {
  if (!noPush && S.stack[S.stack.length - 1] !== name) S.stack.push(name);
  S.screen = name;
  $$('.screen').forEach(el => el.classList.toggle('active', el.id === 'scr-' + name));
  const inFlow = name !== 'projects';
  $('#backBtn').classList.toggle('hide', !inFlow);
  $('#menuBtn').classList.toggle('hide', inFlow);
  $('#stepper').classList.toggle('hide', !inFlow);
  if (!inFlow) {
    $('#scrTitle').textContent = '错题项目';
    $('#scrSub').textContent = `共 ${projects().length} 个项目 · ${fmtDate(todayStr())}`;
  } else {
    $('#scrTitle').textContent = SCREEN_META[name].title;
    $('#scrSub').textContent = subOfCur();
  }
  paintStepper(name);
  if (inFlow) renderWizard();
  else { renderProjects(); renderDock(); }
  $('#main').scrollTop = 0;
}

function subOfCur() {
  const d = S.cur;
  if (!d) return '';
  const parts = [d.subject || '未标注', fmtDate(d.date)];
  if (d.name) parts.push(d.name);
  return parts.join(' · ');
}

function back() {
  if (S.stack.length <= 1) return;
  S.stack.pop();
  const prev = S.stack[S.stack.length - 1];
  if (prev === 'projects') S.cur = null;
  go(prev, true);
}

function paintStepper(name) {
  const cur = SCREEN_META[name].step;
  $$('#stepper .st').forEach(el => {
    const i = +el.dataset.i;
    const done = i < cur;
    el.classList.toggle('on', i === cur);
    el.classList.toggle('done', done);
    el.querySelector('.bub').textContent = done ? '✓' : String(i + 1);
  });
}

function openSide() { $('#shell').classList.add('sideopen'); }
function closeSide() { $('#shell').classList.remove('sideopen'); }

/* ---------- 打开项目 ---------- */
async function openProject(date) {
  let d;
  try { d = await A.project(date); } catch (e) { toast('读取项目失败', true); return; }
  if (d.error) { toast(d.error, true); return; }
  S.cur = d;
  S.curSig = curSig(d);
  S.uploadPct = null;
  S.stack = ['projects'];
  go(startScreenOf(d));
}

function startScreenOf(d) {
  if (d.state === 'done') return 'done';
  if (d.state === 'review') return 'review';
  if (d.state === 'identify') return 'identify';
  return 'collect';
}

/* =====================================================================
   向导屏渲染
   ===================================================================== */
function renderWizard() {
  const d = S.cur;
  if (!d) return;
  $('#scrSub').textContent = subOfCur();
  if (S.screen === 'collect') renderCollect();
  else if (S.screen === 'identify') renderIdentify();
  else if (S.screen === 'review') renderReview();
  else if (S.screen === 'done') renderDone();
  renderDock();
}

/* 图片状态 chip */
function imgChip(x) {
  if (x.state === 'done') {
    const lbl = x.nums && x.nums.length
      ? `✓ 已识别 · 第 ${x.nums.join('、')} 题`
      : (x.title ? '✓ 已识别 · ' + x.title.slice(0, 16) : '✓ 已识别');
    return `<span class="chip ok">${esc(lbl)}</span>`;
  }
  if (x.state === 'failed') return `<span class="chip err">✗ 识别失败：${esc((x.error || '').slice(0, 40))}</span>`;
  if (x.state === 'running') return `<span class="chip run"><span class="spin"></span>识别中…</span>`;
  if (x.state === 'skipped') return `<span class="chip">旧版遗留（不参与识别）</span>`;
  return `<span class="chip">待识别</span>`;
}
function modeChip(m) {
  if (m === 'redbox') return `<span class="chip warn">红框</span>`;
  if (m === 'shot') return `<span class="chip ok">截图</span>`;
  return '';
}
function imgListHTML(items, limit) {
  const arr = (items || []).slice(0, limit || 200);
  return arr.map(x => `
    <div class="item">
      <div class="iconbox">🖼️</div>
      <div class="imeta">
        <div class="iname">${esc(x.name)}</div>
        <div style="display:flex;gap:6px;flex-wrap:wrap">${imgChip(x)}${modeChip(x.mode)}</div>
      </div>
    </div>`).join('');
}

/* ---------- ① 上传图片 ---------- */
function renderCollect() {
  const d = S.cur;
  const sm = summary();
  const running = !!sm.collect_running;
  const url = sm.collect_url || '';
  const im = d.images || { total: 0, done: 0, failed: 0, running: 0, pending: 0, skipped: 0, items: [] };
  const strays = d.strays || [];
  const upPct = S.uploadPct;
  const mkCount = (d.mistakes && d.mistakes.count) || 0;

  const strayCard = strays.length ? `
    <div class="card" style="border-color:${mkCount ? 'var(--line)' : 'var(--amber-border)'};background:${mkCount ? 'var(--card)' : 'var(--amber-card)'}">
      <div class="svc">
        <div class="iconbox">⚠️</div>
        <div class="txt">
          <div class="t1">有 ${strays.length} 张图片放在了项目根目录</div>
          <div class="t2">它们在 <b>02_错题文件/${esc(d.date)}/</b> 根目录，不在 截图/ 里，系统扫不到。</div>
        </div>
      </div>
      ${mkCount
        ? `<div class="hint">这个项目已经有识别结果（${mkCount} 题），这些图是旧版本遗留的，不用管。</div>`
        : `<div class="btnrow tight" style="margin-top:12px">
             <button class="btn primary" onclick="adoptStrays()">📥 移入 截图/ 并识别（${strays.length} 张）</button>
           </div>
           <div class="hint">示例：${strays.slice(0, 3).map(esc).join('、')}${strays.length > 3 ? ' 等' : ''}</div>`}
    </div>` : '';

  $('#scr-collect').innerHTML = `
    ${strayCard}
    <div class="card">
      <div class="svc">
        <div class="iconbox">⬆️</div>
        <div class="txt">
          <div class="t1">上传图片</div>
          <div class="t2">可多选；错题截图 / 红框圈出错题的整页图 都行，系统自动判断怎么识</div>
        </div>
      </div>
      <button class="btn primary" style="margin-top:12px" onclick="document.getElementById('filePick').click()">📷 上传图片</button>
      <input type="file" id="filePick" accept="image/*" multiple style="display:none" onchange="onFilePick(this)">
      ${upPct !== null ? `<div style="margin-top:12px">
        <div class="bar"><i style="width:${upPct}%"></i></div>
        <div class="hint" style="margin-top:6px">上传中 ${upPct}%…</div>
      </div>` : ''}
      <div class="hint">
        <b>什么样的图片有效：</b><br>
        ① <b>错题截图</b>：把错题裁成一张图（一张一题、或一张多题都行，横版/长条）——整张识别；<br>
        ② <b>整页试卷 + 红框</b>：竖版整页图，用红笔把错题圈出来——只识别红框里的题。<br>
        <span style="color:var(--amber-txt)">竖版图但没有红框的，会被当成无效图片退回。</span>
      </div>
    </div>

    <div class="card">
      <div class="svc">
        <div class="iconbox">📱</div>
        <div class="txt">
          <div class="t1">手机扫码上传</div>
          <div class="t2">${running ? '运行中 · ' + esc(url || '地址读取中…') : '未启动（手机端暂时打不开）'}</div>
        </div>
        <span class="dot ${running ? 'ok' : ''}"></span>
      </div>
      <div class="btnrow tight" style="margin-top:12px">
        <button class="btn ${running ? '' : 'primary'}" onclick="toggleCollect()">${running ? '⏹ 停止服务' : '▶ 启动服务'}</button>
        <button class="btn" onclick="toggleQR()">${S.qrOpen ? '收起二维码' : '显示二维码'}</button>
      </div>
      ${S.qrOpen ? `<div class="qrbox">
        <img src="/qr.png" alt="二维码" onerror="this.style.display='none'">
        <div class="qt">手机浏览器打开 <b>${esc(url || '（启动后显示地址）')}</b><br>
          或扫码 → 拍照 / 相册选图 → 自动传到这个项目<br>
          <span style="color:var(--dim3)">手机和电脑要连同一个 WiFi</span></div>
      </div>` : ''}
      <div class="hint">手机传的图和自己传的图都落在 <b>02_错题文件/${esc(d.date)}/截图/</b>，识别规则一样。</div>
    </div>

    <div class="overview">
      <div class="ovtop">
        <span class="n">${im.total}</span>
        <span class="l">张图片</span>
        <span class="r">${im.total ? `已识别 ${im.done}${im.pending ? ` · 待识别 ${im.pending}` : ''}${im.running ? ` · 识别中 ${im.running}` : ''}${im.failed ? ` · 失败 ${im.failed}` : ''}` : ''}</span>
      </div>
      <div class="bar"><i style="width:${im.total ? Math.round(im.done / im.total * 100) : 0}%"></i></div>
      <div class="hint" style="margin-top:9px">
        ${im.total
          ? `识别完 ${im.done}/${im.total} 张${im.skipped ? ` · 旧版遗留 ${im.skipped} 张` : ''}`
          : '还没有图片 —— 点上面「上传图片」，或用手机扫码传'}
      </div>
    </div>

    ${im.total ? `<div class="sechead"><span class="h">项目里的图片</span><span class="r">${im.total} 张</span></div>${imgListHTML(im.items)}` : ''}
  `;
}

async function onFilePick(input) {
  const files = Array.from(input.files || []);
  input.value = '';
  if (!files.length) return;
  uploadFiles(files);
}

function uploadFiles(files) {
  const date = S.cur.date;
  const fd = new FormData();
  fd.append('date', date);
  files.forEach(f => fd.append('files', f, f.name));
  S.uploadPct = 0;
  renderCollect();
  const xhr = new XMLHttpRequest();
  xhr.open('POST', '/api/import_upload');
  xhr.upload.onprogress = e => {
    if (!e.lengthComputable) return;
    S.uploadPct = Math.round(e.loaded / e.total * 100);
    renderCollect();
  };
  xhr.onload = () => {
    S.uploadPct = null;
    let d = null;
    try { d = JSON.parse(xhr.responseText); } catch (e) {}
    if (d && d.ok) {
      toast(d.label || '已上传');
      refreshCur(); loadStatus(true);
    } else {
      toast((d && d.error) || ('上传失败 HTTP ' + xhr.status), true);
      renderCollect();
    }
  };
  xhr.onerror = () => { S.uploadPct = null; toast('网络错误，上传失败', true); renderCollect(); };
  xhr.send(fd);
}

async function doImportFolder() {
  toast('正在打开文件夹选择框…');
  const d = await A.post('/api/import_folder', { date: S.cur.date });
  if (d.error) { toast(d.cancelled ? '已取消' : d.error, true); return; }
  toast(d.label || '已导入');
  refreshCur(); loadStatus(true);
}

function toggleQR() { S.qrOpen = !S.qrOpen; renderCollect(); }

async function adoptStrays() {
  const d = await A.post('/api/project/adopt_strays', { date: S.cur.date });
  if (!d.ok) { toast(d.error || '移入失败', true); return; }
  toast(d.label || '已移入 截图/');
  await refreshCur();
  loadStatus(true);
}

/* ---------- ② 识别 ---------- */
function renderIdentify() {
  const d = S.cur;
  const im = d.images || { total: 0, done: 0, failed: 0, running: 0, pending: 0, skipped: 0, items: [] };
  const mk = d.mistakes || { count: 0, questions: [], json: '', at: '', shot: 0, redbox: 0, suspect: 0 };
  const docs = d.docs || {};
  const jobBox = S.job ? jobNoteHTML() : '';
  const pending = im.pending || 0;
  const failed = im.failed || 0;
  const straysN = (d.strays || []).length;

  const warns = [];
  if (im.total === 0 && !mk.count) {
    warns.push('这个项目还没有图片 —— 回「① 上传图片」上传错题截图或带红框的整页图。');
  }
  if (straysN && im.total === 0) {
    warns.push(`项目根目录还有 ${straysN} 张图没纳入（回「① 上传图片」可一键移入 截图/）。`);
  }
  const warnBox = warns.length
    ? `<div class="warnbox">⚠️ ${warns.join('<br>⚠️ ')}</div>` : '';

  const strayBar = straysN ? `
    <div class="card" style="border-color:var(--amber-border);background:var(--amber-card);padding:12px 14px">
      <div style="font-size:12.5px;color:var(--amber-txt);line-height:1.7">
        项目根目录还有 <b>${straysN}</b> 张图（不在 截图/ 里，系统扫不到）
      </div>
      <div class="btnrow tight" style="margin-top:8px">
        <button class="btn" onclick="runJob('adopt','移入 截图/')" hidden></button>
        <button class="btn primary" onclick="adoptStrays()">📥 移入 截图/ 并识别（${straysN} 张）</button>
      </div>
    </div>` : '';
  $('#scr-identify').innerHTML = `
    ${strayBar}
    <div class="overview">
      <div class="ovtop">
        <span class="n">${im.done}</span>
        <span class="l">/ ${im.total} 张已识别</span>
        <span class="r">${mk.count} 道错题</span>
      </div>
      <div class="bar"><i style="width:${im.total ? Math.round(im.done / im.total * 100) : 0}%"></i></div>
      <div class="hint" style="margin-top:9px">
        ${im.total
          ? `待识别 ${pending} · 识别中 ${im.running} · 失败 ${failed}${im.skipped ? ` · 旧版遗留 ${im.skipped}` : ''}`
          : '还没有图片'}
      </div>
    </div>

    <div class="card">
      <div class="svc">
        <div class="iconbox">🔎</div>
        <div class="txt">
          <div class="t1">识别错题并生成错题集</div>
          <div class="t2">${mk.count ? `${mk.count} 道错题 · ${esc(mk.at || '')}${mk.json ? ' · ' + esc(mk.json) : ''}` : '还没识别出错题'}</div>
        </div>
        <span class="chip ${mk.count ? 'ok' : ''}">${mk.count ? '已识别' : '未识别'}</span>
      </div>
      <div class="btnrow tight" style="margin-top:12px">
        <button class="btn primary" ${im.total ? '' : 'disabled'} onclick="recognize(false)">
          ${pending ? `▶ 识别待处理图片（${pending} 张）` : (mk.count ? '🔄 再识别一次' : '▶ 开始识别')}
        </button>
        <button class="btn" ${im.total ? '' : 'disabled'} onclick="recognize(true)">♻️ 全部重新识别</button>
      </div>
      ${failed ? `<div class="btnrow tight" style="margin-top:8px">
        <button class="btn" onclick="retryFailed()">🔁 重试失败（${failed} 张）</button></div>` : ''}
      <div class="btnrow tight" style="margin-top:8px">
        <button class="btn" onclick="doOpen('open_mistake_set')" ${mk.count ? '' : 'disabled'}>📄 打开错题集</button>
        <button class="btn" onclick="runJob('rebuild','按 JSON 重建错题集')" ${mk.json ? '' : 'disabled'}>🧩 按 JSON 重建</button>
      </div>
      ${S.job ? `<div class="btnrow tight" style="margin-top:8px">
        <button class="btn" onclick="showLogPanel()">📜 查看识别日志${S.job.running ? '（运行中）' : ''}</button></div>` : ''}
      <div class="hint">识别规则（看文件名前缀）：
        横版/长条截图 → 整张识别；竖版整页上有<b>红框</b> → 只识别圈住的题（竖版没红框会报错退回）。
        识别完自动生成 错题集 / 错题数据（Word + JSON）。</div>
      ${warnBox}
      ${jobBox}
    </div>

    ${im.total ? `<div class="sechead"><span class="h">图片识别情况</span><span class="r">${im.total} 张</span></div>${imgListHTML(im.items)}` : ''}
  `;
}

async function recognize(force) {
  if (!S.cur) return;
  // 识别在后台静默跑：不弹日志抽屉、不弹 toast；进度看页面上的「待识别 N · 识别中 N」和图片状态
  await runJob(force ? 'recognize_force' : 'recognize',
               force ? '全部重新识别' : '识别错题',
               { date: S.cur.date, silent: true });
}

async function retryFailed() {
  if (!S.cur) return;
  await runJob('retry_quick', '重试失败的图片', { date: S.cur.date });
}

/* ---------- ③ 审核 ---------- */
function renderReview() {
  const d = S.cur;
  const mk = d.mistakes || { count: 0, questions: [], shown: 0, suspect: 0, shot: 0, redbox: 0 };
  const qs = mk.questions || [];
  const reviewed = d.reviewed_at || '';
  const suspect = mk.suspect || 0;
  const failN = (d.images && d.images.failed) || 0;
  const pendN = (d.images && d.images.pending) || 0;
  const strayN = (d.strays || []).length;
  const pendBar = (pendN > 0 || strayN > 0) ? `
    <div class="card" style="border-color:var(--blue-border);background:var(--blue-bg);padding:12px 14px">
      <div style="font-size:12.5px;color:var(--blue-txt);line-height:1.7">
        检测到新图片：${pendN ? `<b>${pendN}</b> 张还没识别` : ''}${pendN && strayN ? '，' : ''}${strayN ? `根目录 <b>${strayN}</b> 张没放进 截图/` : ''}
        <br><span style="opacity:.8">（直接把图拷进 02_错题文件/${esc(d.date)}/截图/ 也会出现在这里）</span>
      </div>
      <div class="btnrow tight" style="margin-top:8px">
        ${pendN ? `<button class="btn primary" onclick="go('identify')">去识别（${pendN} 张）→</button>` : ''}
        ${strayN ? `<button class="btn" onclick="go('collect')">去 ① 移入 截图/ →</button>` : ''}
      </div>
    </div>` : '';
  const failBar = failN > 0 ? `
    <div class="card" style="border-color:var(--amber-border);background:var(--amber-card);padding:12px 14px">
      <div style="font-size:12.5px;color:var(--amber-txt);line-height:1.7">
        有 <b>${failN}</b> 张图没识别出来（已成功的题已在下面）。
      </div>
      <div class="btnrow tight" style="margin-top:8px">
        <button class="btn" onclick="go('identify')">去「② 识别」看失败原因 / 重试</button>
      </div>
    </div>` : '';

  const suspectBar = suspect > 0 ? `
    <div class="card" style="border-color:var(--amber-border);background:var(--amber-card);padding:12px 14px">
      <div style="font-size:12.5px;color:var(--amber-txt);line-height:1.7">
        ⚠️ 其中 <b>${suspect}</b> 道题来自旧版「无红框整页识别」，可能不是真正的错题（也可能包含整页全部习题）。
        建议核对；不对的话删掉「错题数据_*.json」后重新识别。
      </div>
    </div>` : '';

  const cards = qs.map((q, i) => `
    <div class="qcard" id="q-${i}">
      <div class="qhead">
        <span class="qnum">第 ${esc(q.num || (i + 1))} 题</span>
        ${q.mode ? `<span class="chip">${esc(q.mode)}</span>` : ''}
        ${q.diagram ? `<span class="chip ok">含配图</span>` : ''}
        <span class="qsrc">${esc(q.src || '')}</span>
      </div>
      <div class="qtext">${esc(pretty(q.text))}</div>
      <div class="answers">
        <div class="ans wrong"><div class="k">我的答案</div><div class="v">${esc(pretty(q.wrong || '—'))}</div></div>
        <div class="ans right"><div class="k">正确答案</div><div class="v">${esc(pretty(q.correct || '—'))}</div></div>
      </div>
      <div class="more">
        ${(q.steps || []).length ? `<div class="row"><b>解题步骤</b><ol>${q.steps.map(s => `<li>${esc(pretty(s))}</li>`).join('')}</ol></div>` : ''}
        ${q.analysis ? `<div class="row"><b>错因</b>${esc(pretty(q.analysis))}</div>` : ''}
        ${q.takeaway ? `<div class="row"><b>要点</b>${esc(pretty(q.takeaway))}</div>` : ''}
      </div>
      <div class="qacts">
        <button class="open-btn" onclick="toggleQ(${i})">展开解析</button>
        <button onclick="doOpen('open_mistake_json')">改 JSON</button>
        <button onclick="doOpen('open_mistake_set')">错题集文件</button>
      </div>
    </div>`).join('');

  $('#scr-review').innerHTML = `
    <div class="overview">
      <div class="ovtop">
        <span class="n">${mk.count}</span>
        <span class="l">道错题${mk.shown && mk.shown < mk.count ? `（显示前 ${mk.shown} 道）` : ''}</span>
        <span class="r">${reviewed ? '已审核 ' + esc(reviewed) : '还没审核'}</span>
      </div>
      <div class="hint" style="margin-top:2px">
        ${reviewed
          ? '✅ 这一组已标记为审核通过（错题集定稿）'
          : '逐题看一遍：题干抄错、答案算错就点「改 JSON」改完再点「按 JSON 重建」重出文档；确认无误点下面「审核通过」。'}
      </div>
    </div>

    <div class="card">
      <div class="btnrow tight">
        <button class="btn" onclick="runJob('rebuild', '按 JSON 重建错题集')" ${mk.json ? '' : 'disabled'}>🧩 按 JSON 重建</button>
        <button class="btn" onclick="doOpen('open_mistake_set')">📄 打开错题集</button>
      </div>
      <div class="btnrow tight" style="margin-top:8px">
        <button class="btn" onclick="go('collect')">＋ 还有错题？上传新图片</button>
      </div>
      ${reviewed ? `<div class="btnrow tight" style="margin-top:8px">
        <button class="btn" onclick="markReviewed(false)">↩ 撤销「已审核」</button></div>` : ''}
      ${S.job ? jobNoteHTML() : ''}
      ${S.job ? `<div class="btnrow tight" style="margin-top:8px">
        <button class="btn" onclick="showLogPanel()">📜 查看最近任务日志</button></div>` : ''}
    </div>

    ${pendBar}
    ${failBar}
    ${suspectBar}
    ${qs.length ? cards : `<div class="empty">这个项目还没有识别出的错题<br><span style="font-size:11.5px">回到上一步点「识别」</span></div>`}
  `;
}

function toggleQ(i) {
  const el = document.getElementById('q-' + i);
  if (!el) return;
  el.classList.toggle('open');
  el.querySelector('.open-btn').textContent = el.classList.contains('open') ? '收起' : '展开解析';
}

async function markReviewed(on, silent) {
  const d = await A.post('/api/run/' + (on ? 'mark_reviewed' : 'unmark_reviewed'), { date: S.cur.date });
  if (d.error) { toast(d.error, true); return false; }
  if (!silent) toast(d.label || '已更新');
  await refreshCur();
  loadStatus(true);
  return true;
}

async function reviewPass() {
  const ok = await markReviewed(true, true);
  if (!ok) return;
  toast('已审核通过，错题集定稿 ✓');
  await refreshCur();
  go('done');
}

/* ---------- ④ 完成 ---------- */
function renderDone() {
  const d = S.cur;
  const mk = d.mistakes || { count: 0, shot: 0, redbox: 0 };
  const docs = d.docs || {};
  const im = d.images || { total: 0, done: 0 };

  const fileCard = (icon, name, sub, act) => name ? `
    <div class="fcard">
      <div class="fic">${icon}</div>
      <div style="min-width:0">
        <div class="fn">${esc(name)}</div>
        <div class="fs">${sub}</div>
      </div>
      <div class="fa"><button onclick="doOpen('${act}')">打开</button></div>
    </div>` : '';

  const rows = [
    ['学科', d.subject || '未标注'],
    ['日期', fmtDate(d.date)],
    ['图片', `${im.total} 张（已识别 ${im.done}）`],
    ['错题', `${mk.count} 道（截图 ${mk.shot || 0} · 红框 ${mk.redbox || 0}）`],
    ['审核', d.reviewed_at ? '已审核 ' + d.reviewed_at : '未审核'],
    ['资料夹', `02_错题文件/${d.date}`],
  ];

  $('#scr-done').innerHTML = `
    <div class="donehero">
      <div class="donecheck">✓</div>
      <h2>这次的错题集搞定了</h2>
      <p>${esc(d.subject || '未标注')} · ${fmtDate(d.date)} · ${mk.count} 道错题</p>
    </div>

    <div class="sechead"><span class="h">生成的文件</span><span class="r">${esc(d.date)}</span></div>
    ${fileCard('📄', docs.set_docx, '错题集 · 重做练习版（不含答案）', 'open_mistake_set')}
    ${fileCard('📝', docs.data_docx, '错题数据 · 含答案与解析', 'open_mistake_json')}
    ${fileCard('🧩', docs.json, '错题数据 JSON · 可手工修改后重建', 'open_mistake_json')}
    ${(!docs.set_docx && !docs.data_docx && !docs.json)
      ? `<div class="empty">还没有生成文件</div>` : ''}

    <div class="sechead"><span class="h">项目信息</span><span class="r">来自项目文件夹</span></div>
    <div class="card">
      ${rows.map(([k, v]) => `<div class="irow"><span class="ik">${k}</span><span class="iv">${esc(v)}</span></div>`).join('')}
    </div>
  `;
}

/* ---------- 底部 dock ---------- */
function renderDock() {
  const box = $('#dockInner');
  const dock = $('#dock');
  const screen = S.screen;
  const d = S.cur;

  if (screen === 'projects') {
    const desktop = window.matchMedia('(min-width:960px)').matches;
    box.innerHTML = desktop ? '' : `<button class="btn primary" onclick="newProject()">＋ 新建错题项目</button>`;
    dock.classList.toggle('hide', desktop);
    return;
  }

  if (screen === 'collect') {
    box.innerHTML = `<button class="btn primary" onclick="go('identify')">下一步：识别 →</button>`;
  } else if (screen === 'identify') {
    const hasQ = d && d.mistakes && d.mistakes.count > 0;
    box.innerHTML = `<button class="btn primary" ${hasQ ? '' : 'disabled'} onclick="go('review')">
        ${hasQ ? '下一步：审核（' + d.mistakes.count + ' 题）→' : '先识别并生成错题集'}
      </button>
      <button class="btn text" onclick="go('collect')"><u>＋ 上传新图片</u></button>`;
  } else if (screen === 'review') {
    const reviewed = d && d.reviewed_at;
    const hasQ = d && d.mistakes && d.mistakes.count > 0;
    box.innerHTML = (reviewed
      ? `<button class="btn primary" onclick="go('done')">查看结果 →</button>`
      : `<button class="btn primary" ${hasQ ? '' : 'disabled'} onclick="reviewPass()">✅ 审核通过，定稿</button>`)
      + `
      <button class="btn text" onclick="go('collect')"><u>＋ 还有错题？上传新图片</u></button>`;
  } else if (screen === 'done') {
    box.innerHTML = `
      <div class="sub">
        <button class="btn" onclick="doOpen('open_mistake_set')">📄 错题集</button>
        <button class="btn" onclick="doOpen('open_snap_dir')">📁 截图文件夹</button>
      </div>
      <button class="btn primary" onclick="backToProjects()">返回项目列表</button>
      <button class="btn text" onclick="go('collect')"><u>＋ 还有错题？上传新图片</u></button>`;
  }
  dock.classList.toggle('hide', !box.innerHTML.trim());
}

function backToProjects() {
  S.cur = null;
  S.stack = ['projects'];
  go('projects', true);
  loadStatus(true);
}

/* =====================================================================
   任务 / 日志
   ===================================================================== */
function jobNoteHTML() {
  if (!S.job || !S.job.running) return '';
  const tail = S.job.lines.slice(-8).join('\n');
  return `<div class="jobnote">⏳ ${esc(S.job.title || '')}\n${esc(tail)}</div>`;
}

async function runJob(action, title, opts) {
  opts = opts || {};
  const silent = !!opts.silent;
  const body = Object.assign({ date: S.cur ? S.cur.date : '' }, opts);
  delete body.silent;
  const d = await A.post('/api/run/' + action, body);
  if (d.error) { toast(d.error, true); return null; }
  if (d.job_id) {
    startJob(d.job_id, title || d.label || action, silent);
  } else if (d.open) {
    toast('已打开：' + (d.label || ''));
  } else if (d.label && !silent) {
    toast(d.label);
  }
  return d;
}

function startJob(id, title, silent) {
  S.job = { id, title, lines: [], running: true, rc: null, silent: !!silent };
  if (!silent) {
    $('#logpanel').classList.add('on');
    $('#logTitle').textContent = title;
  }
  renderJob();
  pollJob();
}

/* 需要时手动看日志（识别是静默跑的，这里点开才有） */
function showLogPanel() {
  if (!S.job) { toast('还没有任务日志'); return; }
  $('#logpanel').classList.add('on');
  $('#logTitle').textContent = S.job.title;
  renderJob();
}

async function pollJob() {
  const job = S.job;
  if (!job) return;
  let j;
  try { j = await A.job(job.id); } catch (e) { setTimeout(pollJob, 1200); return; }
  if (S.job !== job) return;
  job.lines = j.lines || [];
  job.running = !!j.running;
  job.rc = j.rc;
  renderJob();
  if (job.running) {
    setTimeout(pollJob, 800);
  } else {
    const ok = j.rc === 0;
    if (!job.silent) {
      toast((ok ? '完成：' : '结束（返回码 ' + j.rc + '）：') + job.title, !ok);
    }
    if (S.cur) refreshCur();
    loadStatus(true);
  }
}

function renderJob() {
  const job = S.job;
  if (!job) return;
  const st = $('#logState');
  st.className = 'chip ' + (job.running ? 'run' : (job.rc === 0 ? 'ok' : 'err'));
  st.innerHTML = job.running ? '<span class="spin"></span>运行中' : (job.rc === 0 ? '✓ 完成' : '✗ 结束');
  $('#logTitle').textContent = job.title;
  const box = $('#logBody');
  box.innerHTML = (job.lines || []).map(l => {
    const cls = /✓|完成|成功|已生成|ok/i.test(l) ? 'ok' : (/error|失败|错误|Traceback/i.test(l) ? 'err' : '');
    return `<div class="${cls}">${esc(l)}</div>`;
  }).join('') || '<div>（等待输出…）</div>';
  box.scrollTop = box.scrollHeight;
  document.querySelectorAll('.jobnote').forEach(el => {
    el.textContent = (job.running ? '⏳ ' : '') + job.title + '\n' + (job.lines || []).slice(-8).join('\n');
  });
}

function hideLog() {
  $('#logpanel').classList.remove('on');
}

/* =====================================================================
   打开文件 / 上传服务 / 全局操作
   ===================================================================== */
async function doOpen(action) {
  if (!S.cur) return;
  const d = await A.post('/api/run/' + action, { date: S.cur.date });
  if (d.error) { toast(d.error, true); return; }
  if (d.open) toast('已打开：' + (d.label || '').slice(0, 60));
  else if (d.ok && d.label) toast(d.label);
}

async function toggleCollect() {
  const running = !!(summary().collect_running);
  const action = running ? 'stop' : 'start';
  const d = await A.post('/api/collect/' + action, {});
  if (d.error) { toast(d.error, true); return; }
  toast(running ? '已停止上传服务' : (d.already ? '上传服务已经在运行' : '已启动上传服务'));
  await sleep(600);
  await loadStatus(true);
  if (S.cur) refreshCur(true);
  if (S.screen === 'collect') renderCollect();
}

async function showArchive() {
  closeSide();
  const d = await A.archive();
  openSheet('学习档案', `<div class="mdtext">${esc(d.text || '（学习档案还是空的）')}</div>`,
    `<button class="btn" onclick="closeSheet()">关闭</button>`);
}

async function showRepeat() {
  closeSide();
  const rep = (S.status && S.status.repeat) || {};
  const d = await A.repeatReport();
  const top = (rep.top || []).map(r =>
    `<div class="irow"><span class="ik">${r.wrong_count} 次</span>
      <span class="iv">${esc(r.label || '')}${(r.dates || []).length ? ' · ' + esc((r.dates || []).join(' / ')) : ''}</span></div>`).join('');
  openSheet('重复错题',
    `<div class="hint" style="margin:0 0 10px">上次扫描：${esc(rep.scanned_at || '还没扫描过')} · 命中 ${rep.repeated_count || 0} 条（累计错 ≥ ${rep.min_count || 2} 次）</div>
     ${top ? `<div class="card">${top}</div>` : ''}
     ${d.text ? `<div class="mdtext" style="max-height:280px;overflow:auto">${esc(d.text)}</div>` : ''}`,
    `<button class="btn" onclick="runRepeatScan()">♻️ 扫描</button>
     <button class="btn primary" onclick="runRepeatDrill()">🎯 专项出题 ×5</button>`);
}

async function runRepeatScan() {
  closeSheet();
  const d = await A.post('/api/run/repeat_scan', {});
  if (d.error) { toast(d.error, true); return; }
  if (d.job_id) startJob(d.job_id, '扫描重复错题');
}

async function runRepeatDrill() {
  closeSheet();
  const d = await A.post('/api/run/repeat_practice', { count: 5 });
  if (d.error) { toast(d.error, true); return; }
  if (d.job_id) startJob(d.job_id, '重复错题专项出题 ×5');
}

async function quitApp() {
  if (!confirm('退出看板？手机上传服务（开机自启那份）会继续保留。')) return;
  await A.post('/api/shutdown', {});
  document.body.innerHTML = '<div style="padding:40px;color:var(--mut);font-family:sans-serif;text-align:center">看板已退出，可以关闭这个标签页了。</div>';
}

/* =====================================================================
   新建 / 编辑项目
   ===================================================================== */
let newPickSubject = '数学';

function newProject() {
  closeSide();
  const subjChips = SUBJECT_PRESETS.map(s =>
    `<button class="pickrole ${s === newPickSubject ? 'on' : ''}" data-k="${s}">${s}</button>`).join('');
  openSheet('新建错题项目',
    `<div class="field"><label>学科</label>
       <div class="pickrow" id="nSubj">${subjChips}</div>
       <div style="margin-top:8px"><input id="nSubjCustom" placeholder="其它学科（填了就以这个为准）"></div>
     </div>
     <div class="field"><label>日期</label><input type="date" id="nDate" value="${todayStr()}"></div>
     <div class="field"><label>项目名称（可不填，自动显示为 学科 · 日期）</label>
       <input id="nName" placeholder="例如：二次函数 · 错题整理"></div>`,
    `<button class="btn" onclick="closeSheet()">取消</button>
     <button class="btn primary" onclick="createProject()">创建并上传图片</button>`);
  $$('#nSubj .pickrole').forEach(b => {
    b.onclick = () => {
      newPickSubject = b.dataset.k;
      $$('#nSubj .pickrole').forEach(x => x.classList.toggle('on', x === b));
    };
  });
}

async function createProject() {
  const custom = ($('#nSubjCustom').value || '').trim();
  const subject = custom || newPickSubject;
  const date = $('#nDate').value || todayStr();
  const name = ($('#nName').value || '').trim();
  const d = await A.post('/api/project/create', { date, subject, name });
  if (!d.ok) { toast(d.error || '创建失败', true); return; }
  closeSheet();
  toast(d.label || '已创建');
  await loadStatus(true);
  openProject(date);
}

function projectMenu(date) {
  const p = projects().find(x => x.date === date) || { subject: '', name: '' };
  openSheet(`项目设置 · ${date}`,
    `<div class="field"><label>学科</label>
       <div class="pickrow" id="mSubj">${SUBJECT_PRESETS.map(s =>
         `<button class="pickrole ${p.subject === s ? 'on' : ''}" data-k="${s}">${s}</button>`).join('')}</div>
       <div style="margin-top:8px"><input id="mSubjCustom" value="${esc(p.subject || '')}" placeholder="或直接填学科名"></div>
     </div>
     <div class="field"><label>项目名称</label><input id="mName" value="${esc(p.name || '')}" placeholder="留空则显示 学科 · 日期"></div>
     <div class="hint">只改显示信息（写进 02_错题文件/${date}/.project.json），不会动任何图片和文档。</div>`,
    `<button class="btn" onclick="closeSheet()">取消</button>
     <button class="btn primary" onclick="saveProjectInfo('${date}')">保存</button>`);
  $$('#mSubj .pickrole').forEach(b => {
    b.onclick = () => {
      $('#mSubjCustom').value = b.dataset.k;
      $$('#mSubj .pickrole').forEach(x => x.classList.toggle('on', x === b));
    };
  });
}

async function saveProjectInfo(date) {
  const subject = ($('#mSubjCustom').value || '').trim();
  const name = ($('#mName').value || '').trim();
  const d = await A.post('/api/project/name', { date, subject, name });
  if (d.error) { toast(d.error, true); return; }
  closeSheet();
  toast(d.label || '已保存');
  await loadStatus(true);
  if (S.cur && S.cur.date === date) refreshCur();
}

/* =====================================================================
   弹层 / toast
   ===================================================================== */
function openSheet(title, bodyHTML, footHTML) {
  $('#sheetTitle').textContent = title;
  $('#sheetBody').innerHTML = bodyHTML;
  $('#sheetFoot').innerHTML = footHTML || `<button class="btn" onclick="closeSheet()">关闭</button>`;
  $('#sheet').classList.add('on');
}
function closeSheet() { $('#sheet').classList.remove('on'); }

let toastTimer = null;
function toast(msg, bad) {
  const el = $('#toast');
  el.textContent = msg;
  el.className = 'toast on' + (bad ? ' bad' : '');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.className = 'toast' + (bad ? ' bad' : ''); }, 2600);
}

async function manualRefresh() {
  await loadStatus(true);
  if (S.cur) await refreshCur(true);
  toast('已刷新');
}

/* =====================================================================
   主题：随時間自动切深浅（06:00–18:00 浅色，18:00–次日06:00 深色）
   点右上角 ☀️/🌙 可手动切：自动 → 浅色 → 深色 → 自动（记在 localStorage）
   ===================================================================== */
const THEME_KEY = 'll_theme';
const THEME_MODES = ['auto', 'light', 'dark'];
function themeMode() { try { return localStorage.getItem(THEME_KEY) || 'auto'; } catch (e) { return 'auto'; } }
function themeByTime() { const h = new Date().getHours(); return (h >= 6 && h < 18) ? 'light' : 'dark'; }
function currentTheme() {
  const m = themeMode();
  return (m === 'light' || m === 'dark') ? m : themeByTime();
}
function applyTheme(noRerender) {
  const m = themeMode();
  const t = currentTheme();
  const changed = document.documentElement.dataset.theme !== t;
  document.documentElement.dataset.theme = t;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute('content', t === 'light' ? '#f5f7fa' : '#0e1014');
  const btn = document.getElementById('themeBtn');
  if (btn) {
    btn.textContent = t === 'light' ? '☀️' : '🌙';
    btn.title = '主题：' + (m === 'auto'
      ? ('自动按时间（现在是' + (t === 'light' ? '浅色' : '深色') + '）')
      : (m === 'light' ? '浅色' : '深色')) + ' · 点击切换';
  }
  if (changed && !noRerender) {
    if (S.screen === 'projects') { renderProjects(); renderSide(); }
    else if (S.cur) renderWizard();
  }
}
function toggleTheme() {
  const cur = themeMode();
  const next = THEME_MODES[(THEME_MODES.indexOf(cur) + 1) % THEME_MODES.length];
  try { localStorage.setItem(THEME_KEY, next); } catch (e) {}
  applyTheme();
  toast(next === 'auto' ? '主题：自动（6:00–18:00 浅色 / 其余深色）'
        : (next === 'light' ? '主题：浅色' : '主题：深色'));
}
setInterval(() => {
  const before = document.documentElement.dataset.theme;
  applyTheme(true);
  const after = document.documentElement.dataset.theme;
  if (after !== before) { applyTheme(); toast('已按时间切换为' + (after === 'light' ? '浅色' : '深色') + '主题'); }
}, 60000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) applyTheme(true); });

/* =====================================================================
   启动
   ===================================================================== */
let rzTimer = null;
window.addEventListener('resize', () => {
  clearTimeout(rzTimer);
  rzTimer = setTimeout(() => {
    renderDock();
    if (S.screen === 'projects') renderProjects();
  }, 150);
});

(async function boot() {
  applyTheme(true);
  await loadStatus();
  go('projects');
  startPoll();
})();
</script>
</body>
</html>
"""
