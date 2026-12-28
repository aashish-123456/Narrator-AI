"""Plain HTML for the sign-in pages (served before Streamlit). Design: Narrator_AI_login_mockup.png."""
from __future__ import annotations

import html

_CSS = """
:root{--navy:#14164a;--indigo:#4f46e5;--violet:#7c5cf0;--cyan:#22c3e6;--ink:#0f172a;--muted:#5b6478;--line:#dfe3ee}
*{box-sizing:border-box;margin:0;padding:0}
html,body{height:100%}
body{font-family:"Segoe UI Variable Text","Segoe UI",system-ui,sans-serif;color:var(--ink);display:grid;
 grid-template-columns:57% 43%;min-height:100vh;background:#fff}
.story{position:relative;overflow:hidden;background:radial-gradient(120% 90% at 0% 0%,#262a86 0%,var(--navy) 55%,#0d0f33 100%);
 color:#e8eaff;padding:64px 72px}
.pix{position:absolute;inset:0;background-image:radial-gradient(rgba(124,92,240,.18) 1.2px,transparent 1.3px);
 background-size:26px 26px;-webkit-mask-image:linear-gradient(90deg,#000 0%,transparent 70%);mask-image:linear-gradient(90deg,#000 0%,transparent 70%)}
.story h2{position:relative;font-family:"Segoe UI Variable Display","Segoe UI",sans-serif;font-weight:600;font-size:40px;
 line-height:1.15;letter-spacing:-.5px;max-width:560px}
.story p{position:relative;margin-top:16px;font-size:17px;line-height:1.55;color:#b9bdf0;max-width:500px}
.flow{position:absolute;left:72px;right:60px;bottom:64px;height:440px}
.src{position:absolute;left:0;width:188px;background:#fff;border-radius:10px;padding:14px 16px;box-shadow:0 18px 40px rgba(5,6,30,.45)}
.src b{display:block;font-size:13px;color:var(--navy);margin-bottom:9px}
.src i{display:block;height:6px;border-radius:3px;background:#e4e7f3;margin:6px 0}.src i.s{width:62%}.src i.m{width:84%}
.src.p{top:0;transform:rotate(-4deg)}.src.a{top:150px;left:26px;transform:rotate(2deg)}.src.t{top:300px;transform:rotate(-2deg)}
.bars{display:flex;gap:5px;align-items:flex-end;height:30px;margin-top:6px}.bars span{flex:1;border-radius:2px;background:linear-gradient(var(--violet),var(--indigo))}
svg.links{position:absolute;left:190px;top:0;width:250px;height:440px}
.csr{position:absolute;right:0;top:40px;width:330px;background:#fff;border-radius:12px;padding:20px 22px 18px;box-shadow:0 30px 60px rgba(5,6,30,.55);color:var(--ink)}
.csr .hd{display:flex;justify-content:space-between;align-items:baseline;border-bottom:1px solid var(--line);padding-bottom:10px;margin-bottom:10px}
.csr .hd b{font-size:15px;color:var(--navy)}.csr .hd small{font-size:11.5px;color:var(--muted)}
.sec{display:flex;gap:10px;align-items:center;padding:7px 0;font-size:13px}
.sec em{font-style:normal;width:30px;color:var(--indigo);font-weight:600}
.sec .bar{flex:1;height:6px;border-radius:3px;background:#eef0f7;overflow:hidden}.sec .bar u{display:block;height:100%;background:linear-gradient(90deg,var(--indigo),var(--cyan))}
.sec .ok{margin-left:auto;width:16px;height:16px;border-radius:50%;background:#e7f7ec;color:#16a34a;font-size:11px;display:grid;place-items:center}
.form{display:flex;flex-direction:column;justify-content:center;padding:48px 120px 48px 96px;background:linear-gradient(#fff,#fbfbfe)}
.form img{width:300px;margin:0 0 40px -6px}
h1{font-family:"Segoe UI Variable Display","Segoe UI",sans-serif;font-size:30px;font-weight:600;letter-spacing:-.3px;color:var(--navy)}
.sub{margin-top:8px;color:var(--muted);font-size:15px;line-height:1.5}
label{display:block;margin:22px 0 8px;font-size:14px;font-weight:600;color:#2b3150}
input[type=text],input[type=password]{width:100%;height:48px;border:1.5px solid var(--line);border-radius:10px;padding:0 14px;
 font:inherit;font-size:15px;color:var(--ink);background:#fff;outline:none}
input[type=text]:focus,input[type=password]:focus{border-color:var(--indigo);box-shadow:0 0 0 4px rgba(79,70,229,.14)}
.pw{position:relative}.pw button{position:absolute;right:10px;top:12px;border:0;background:none;color:#8a91a8;font-family:inherit;font-weight:600;font-size:13px;cursor:pointer}
.row{display:flex;align-items:center;gap:8px;margin-top:16px;font-size:14px;color:var(--muted)}
.row input{width:17px;height:17px;accent-color:var(--indigo)}
.btn{margin-top:26px;width:100%;height:50px;border:0;border-radius:10px;background:linear-gradient(90deg,var(--indigo),var(--violet));
 color:#fff;font-family:inherit;font-weight:600;font-size:16px;cursor:pointer;box-shadow:0 10px 24px rgba(79,70,229,.32)}
.btn:focus-visible,.gbtn:focus-visible{outline:3px solid var(--cyan);outline-offset:2px}
.or{display:flex;align-items:center;gap:12px;margin:22px 0 0;color:#9aa1b5;font-size:13px}.or:before,.or:after{content:"";flex:1;height:1px;background:var(--line)}
.gbtn{margin-top:16px;display:flex;align-items:center;justify-content:center;gap:10px;height:48px;border:1.5px solid var(--line);
 border-radius:10px;background:#fff;color:#2b3150;font-weight:600;font-size:15px;text-decoration:none}
.err{margin-top:20px;padding:11px 14px;border-radius:10px;background:#fdecec;border:1px solid #f6c9c9;color:#9b1c1c;font-size:14px;line-height:1.45}
.info{margin-top:20px;padding:11px 14px;border-radius:10px;background:#eef0ff;border:1px solid #dcdffd;color:#2d2a8c;font-size:14px;line-height:1.45}
.note{margin-top:22px;font-size:13.5px;color:var(--muted);line-height:1.5}
@media (max-width:980px){body{grid-template-columns:1fr}.story{display:none}.form{padding:40px 28px}}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
"""

_STORY = """<section class="story" aria-hidden="true"><div class="pix"></div>
<h2>Your protocol, SAP and TLFs become a clinical study report.</h2>
<p>Sign in to upload study documents, build the CSR and pick up drafts your team has started.</p>
<div class="flow">
 <div class="src p"><b>Protocol</b><i class="m"></i><i></i><i class="s"></i><i class="m"></i></div>
 <div class="src a"><b>Statistical analysis plan</b><i></i><i class="m"></i><i class="s"></i></div>
 <div class="src t"><b>Tables, listings, figures</b><div class="bars"><span style="height:60%"></span><span style="height:90%"></span><span style="height:45%"></span><span style="height:75%"></span><span style="height:30%"></span></div></div>
 <svg class="links" viewBox="0 0 250 440" fill="none"><defs><linearGradient id="g" x1="0" x2="1"><stop offset="0" stop-color="#7c5cf0" stop-opacity=".2"/><stop offset="1" stop-color="#22c3e6"/></linearGradient></defs>
  <path d="M0 50 C120 50 120 170 250 170" stroke="url(#g)" stroke-width="2"/><path d="M20 200 C130 200 130 210 250 210" stroke="url(#g)" stroke-width="2"/><path d="M0 350 C120 350 120 250 250 250" stroke="url(#g)" stroke-width="2"/></svg>
 <div class="csr"><div class="hd"><b>Clinical study report</b><small>ICH E3</small></div>
  <div class="sec"><em>2</em>Synopsis<span class="ok">✓</span></div>
  <div class="sec"><em>9</em>Investigational plan<span class="ok">✓</span></div>
  <div class="sec"><em>10</em>Study patients<span class="ok">✓</span></div>
  <div class="sec"><em>11</em>Efficacy evaluation<span class="bar"><u style="width:72%"></u></span></div>
  <div class="sec"><em>12</em>Safety evaluation<span class="bar"><u style="width:38%"></u></span></div>
  <div class="sec"><em>14</em>Tables and figures<span class="bar"><u style="width:12%"></u></span></div>
 </div></div></section>"""

_GOOGLE_ICON = ('<svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true"><path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z"/>'
                '<path fill="#FF3D00" d="M6.3 14.7l6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z"/>'
                '<path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z"/>'
                '<path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z"/></svg>')

_SHOW_JS = ("<script>document.querySelectorAll('.pw button').forEach(function(b){b.addEventListener('click',function(){"
            "var i=b.previousElementSibling;var s=i.type==='password';i.type=s?'text':'password';b.textContent=s?'Hide':'Show';});});</script>")


def _e(s) -> str:
    return html.escape("" if s is None else str(s), quote=True)


def _pw(name: str, autocomplete: str, autofocus: bool = False) -> str:
    af = " autofocus" if autofocus else ""
    return (f'<div class="pw"><input type="password" id="{name}" name="{name}" autocomplete="{autocomplete}" required{af}>'
            '<button type="button" aria-label="Show password">Show</button></div>')


def _shell(title: str, body: str) -> str:
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{_e(title)} · Narrator AI</title><link rel='icon' href='/auth/static/logo.png'><style>{_CSS}</style></head>"
            f"<body>{_STORY}<main class='form'><img src='/auth/static/logo.png' alt='Narrator AI'>{body}</main>{_SHOW_JS}</body></html>")


def _t(s) -> str:
    """Escape for text content (apostrophes are safe outside attributes)."""
    return html.escape("" if s is None else str(s), quote=False)


def _msg(error: str = "", info: str = "") -> str:
    out = ""
    if error:
        out += f"<div class='err' role='alert'>{_t(error)}</div>"
    if info:
        out += f"<div class='info' role='status'>{_t(info)}</div>"
    return out


def login_page(*, csrf: str, google: bool, error: str = "", info: str = "", username: str = "") -> str:
    g = ""
    if google:
        g = f"<div class='or'>or</div><a class='gbtn' href='/auth/google'>{_GOOGLE_ICON}Continue with Google</a>"
    body = (f"<h1>Sign in</h1><p class='sub'>Use the username and password from your administrator.</p>{_msg(error, info)}"
            f"<form method='post' action='/login'><input type=\"hidden\" name=\"csrf\" value=\"{_e(csrf)}\">"
            f"<label for='username'>Username</label><input type='text' id='username' name='username' value='{_e(username)}' "
            "autocomplete='username' autocapitalize='none' spellcheck='false' required autofocus>"
            f"<label for='password'>Password</label>{_pw('password', 'current-password')}"
            "<label class='row' style='font-weight:400;margin:16px 0 0'><input type='checkbox' name='remember'>Keep me signed in on this computer</label>"
            f"<button class='btn' type='submit'>Sign in</button></form>{g}"
            "<p class='note'>Forgot your password? Ask your administrator to reset it.<br>"
            "After 5 wrong attempts, sign-in pauses for 15 minutes.</p>")
    return _shell("Sign in", body)


def setup_page(*, csrf: str, error: str = "", info: str = "", full_name: str = "", username: str = "") -> str:
    body = ("<h1>Create the administrator account</h1><p class='sub'>Enter the setup code shown in the Narrator AI "
            f"console window, then choose the administrator's username and password.</p>{_msg(error, info)}"
            f"<form method='post' action='/setup'><input type=\"hidden\" name=\"csrf\" value=\"{_e(csrf)}\">"
            "<label for='code'>Setup code</label><input type='text' id='code' name='code' autocomplete='off' required autofocus>"
            f"<label for='full_name'>Full name</label><input type='text' id='full_name' name='full_name' value='{_e(full_name)}' required>"
            f"<label for='username'>Username</label><input type='text' id='username' name='username' value='{_e(username)}' "
            "autocomplete='username' autocapitalize='none' spellcheck='false' required>"
            f"<label for='password'>Password</label>{_pw('password', 'new-password')}"
            f"<label for='confirm'>Confirm password</label>{_pw('confirm', 'new-password')}"
            "<button class='btn' type='submit'>Create administrator</button></form>"
            "<p class='note'>Passwords need at least 10 characters.</p>")
    return _shell("Set up Narrator AI", body)


def change_password_page(*, csrf: str, forced: bool, error: str = "", info: str = "") -> str:
    sub = ("Your administrator gave you a temporary password. Choose your own to continue."
           if forced else "Enter your current password, then choose a new one.")
    body = (f"<h1>Choose a new password</h1><p class='sub'>{_t(sub)}</p>{_msg(error, info)}"
            f"<form method='post' action='/change-password'><input type=\"hidden\" name=\"csrf\" value=\"{_e(csrf)}\">"
            f"<label for='current'>Current password</label>{_pw('current', 'current-password', True)}"
            f"<label for='new'>New password</label>{_pw('new', 'new-password')}"
            f"<label for='confirm'>Confirm new password</label>{_pw('confirm', 'new-password')}"
            "<button class='btn' type='submit'>Save new password</button></form>"
            "<p class='note'>Passwords need at least 10 characters.</p>")
    return _shell("Choose a new password", body)


def message_page(title: str, text: str) -> str:
    return _shell(title, f"<h1>{_t(title)}</h1><p class='sub'>{_t(text)}</p>"
                         "<a class='gbtn' href='/login'>Back to sign in</a>")
