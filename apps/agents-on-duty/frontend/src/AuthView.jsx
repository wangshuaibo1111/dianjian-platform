import { useState } from "react";
import { api } from "./api.js";

export default function AuthView({ onLogin }) {
  // 生产可构建时关闭本地账号入口；后端 ALLOW_LOCAL_LOGIN 仍是最终防线。
  const allowLocalLogin = import.meta.env.VITE_ALLOW_LOCAL_LOGIN !== "false";
  const [unified, setUnified] = useState(true);
  // 演示默认用客户账号；客服/管理员账号可在手机号框里切换。
  const [phone, setPhone] = useState("13900000001");
  const [code, setCode] = useState("");
  const [registerMode, setRegisterMode] = useState(false);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [hint, setHint] = useState("");
  const [busy, setBusy] = useState(false);

  async function sendCode() {
    setError("");
    setHint("");
    setBusy(true);
    try {
      const data = await api("/api/auth/unified/send-code", {
        method: "POST",
        body: JSON.stringify({ phone: phone.trim() }),
      });
      if (data.demo_code) {
        setCode(data.demo_code);
        setHint(`演示环境验证码已自动填入：${data.demo_code}`);
      } else {
        setHint("验证码已发送，请查看短信或服务端日志。");
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function submitUnified(event) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      const data = await api("/api/auth/unified/login", {
        method: "POST",
        body: JSON.stringify({
          phone: phone.trim(),
          code: code.trim(),
        }),
      });
      onLogin(data.user);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function submitLegacy(event) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      const data = await api(`/api/auth/${registerMode ? "register" : "login"}`, {
        method: "POST",
        body: JSON.stringify({ username: username.trim(), password }),
      });
      onLogin(data.user);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-shell">
      <section className="auth-visual">
        <div className="auth-brand">
          <span className="brand-mark">店</span>
          <div><strong>店见</strong><span>售后中心</span></div>
        </div>
        <div className="auth-visual-copy">
          <span className="eyebrow light">AFTER-SALES, REIMAGINED</span>
          <h1>买完之后，<br /><em>也有人认真处理。</em></h1>
          <p>统一账号登录，订单、退款、人工客服一站式处理，处理进度随时可查。</p>
          <div className="auth-points">
            <span><span className="auth-check">✓</span> 7 天无理由退货</span>
            <span><span className="auth-check">✓</span> 人工审核可追踪</span>
            <span><span className="auth-check">✓</span> 退款进度实时同步</span>
          </div>
        </div>
        <div className="auth-visual-foot">DIANJIAN × AFTER-SALES AGENT</div>
      </section>
      <section className="auth-panel">
        <span className="auth-kicker">欢迎回来</span>
        <h1>登录售后中心</h1>
        <p className="muted">
          {unified
            ? "使用店见手机号登录，处理你的订单与售后"
            : "开发账号密码登录（本地调试用）"}
        </p>
        {unified && (
          <p className="muted auth-demo-accounts">
            演示账号：客户 13900000001 · 客服 13900000002 · 管理员 13800138000
          </p>
        )}
        {unified ? (
          <form onSubmit={submitUnified}>
            <label>
              手机号
              <input
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                required
                autoComplete="tel"
                placeholder="13800138000"
              />
            </label>
            <label>
              验证码
              <div className="inline-field">
                <input
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  required
                  autoComplete="one-time-code"
                />
                <button
                  type="button"
                  className="text-button"
                  onClick={sendCode}
                  disabled={busy || !phone.trim()}
                >
                  发送验证码
                </button>
              </div>
            </label>
            {hint && <p className="muted">{hint}</p>}
            {error && <p className="error">{error}</p>}
            <button className="primary" disabled={busy}>
              {busy ? "处理中..." : "登录"}
            </button>
          </form>
        ) : (
          <form onSubmit={submitLegacy}>
            <label>
              用户名
              <input
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                minLength="3"
                required
                autoComplete="username"
              />
            </label>
            <label>
              密码
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                minLength="6"
                required
                autoComplete={registerMode ? "new-password" : "current-password"}
              />
            </label>
            {error && <p className="error">{error}</p>}
            <button className="primary" disabled={busy}>
              {busy ? "处理中..." : registerMode ? "注册并登录" : "登录"}
            </button>
            <button
              type="button"
              className="text-button"
              onClick={() => {
                setRegisterMode(!registerMode);
                setError("");
              }}
            >
              {registerMode ? "已有账户？返回登录" : "还没有账户？立即注册"}
            </button>
          </form>
        )}
        {allowLocalLogin && (
          <button
            className="text-button"
            onClick={() => {
              setUnified(!unified);
              setError("");
              setHint("");
            }}
          >
            {unified ? "使用开发账号密码登录" : "返回手机号验证码登录"}
          </button>
        )}
      </section>
    </main>
  );
}
