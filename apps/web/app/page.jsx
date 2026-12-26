"use client";
import { useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  ChevronRight,
  ShoppingBag,
  MapPin,
  Plus,
  Minus,
  Utensils,
  Clock3,
  Activity,
  UserRound,
  ArrowRight,
  Check,
  Leaf,
  Trash2,
} from "lucide-react";
import { Genie, Dish } from "./Art";

const demo = {
  city: "Bengaluru",
  diet: "veg",
  allergens: ["peanut"],
  budget: 500,
};
const empty = { items: [], total: 0 };
const POST = (body) => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});
async function api(path, token, options = {}) {
  const res = await fetch("/api/" + path, {
    ...options,
    headers: {
      ...options.headers,
      ...(token ? { Authorization: "Bearer " + token } : {}),
    },
  });
  if (!res.ok)
    throw Error(
      res.status === 401
        ? "Session expired. Sign in again."
        : "Could not connect. Check your credentials or enable local demo accounts.",
    );
  return res.json();
}
function Lines({ cart, send, busy }) {
  return cart.items.map(({ dish, quantity }) => (
    <div className="line" key={dish.id}>
      <div>
        <b>{dish.name}</b>
        <small>
          {dish.id} · {quantity} × ₹{dish.price}
        </small>
      </div>
      {send && (
        <span className="step">
          <button
            aria-label={"Decrease " + dish.name}
            disabled={busy}
            onClick={() =>
              send(
                quantity === 1
                  ? "remove " + dish.id
                  : "set " + dish.id + " " + (quantity - 1),
              )
            }
          >
            {quantity === 1 ? <Trash2 /> : <Minus />}
          </button>
          {quantity}
          <button
            aria-label={"Increase " + dish.name}
            disabled={busy}
            onClick={() => send("set " + dish.id + " " + (quantity + 1))}
          >
            <Plus />
          </button>
        </span>
      )}
      <b>₹{quantity * dish.price}</b>
    </div>
  ));
}
function Results({ event, send, busy }) {
  const [all, expand] = useState(false);
  if (!event.rows.length) return null;
  return (
    <section className="receipt">
      <strong>{event.title}</strong>
      {event.rows.slice(0, all ? undefined : 4).map((r) => (
        <div className="line" key={r.id}>
          <div>
            <b>{r.name}</b>
            <small>
              {r.id} · {r.cuisine || r.veg_type} ·{" "}
              {r.price ? "₹" + r.price : "★ " + r.rating}{" "}
              {r.eta_minutes ? " · " + r.eta_minutes + " min" : ""}
            </small>
            {r.allergens?.length > 0 && (
              <small>Contains {r.allergens.join(", ")}</small>
            )}
          </div>
          <button
            className="chip"
            disabled={busy || r.is_open === false}
            onClick={() =>
              send(
                (event.source
                  ? "swap " + event.source + " "
                  : r.price
                    ? "add "
                    : "menu ") + r.id,
              )
            }
          >
            {event.source
              ? "Swap"
              : r.price
                ? "Add +"
                : r.is_open
                  ? "Menu"
                  : "Closed"}
          </button>
        </div>
      ))}
      {event.rows.length > 4 && (
        <button className="link" onClick={() => expand(!all)}>
          {all ? "Show less" : "Show all " + event.rows.length}
        </button>
      )}
    </section>
  );
}
export default function Home() {
  const [profile, setProfile] = useState(demo),
    [tracking, setTracking] = useState(null),
    [mode, setMode] = useState("Connecting"),
    [cart, setCart] = useState(empty),
    [items, setItems] = useState([]),
    [text, setText] = useState(""),
    [busy, setBusy] = useState(false),
    [pending, setPending] = useState(null),
    [trace, setTrace] = useState([]),
    [featured, setFeatured] = useState([]),
    [error, setError] = useState(""),
    [orders, setOrders] = useState([]);
  const login = useRef(),
    history = useRef(),
    bottom = useRef(),
    token = useRef(""),
    sending = useRef(false);
  async function sync(key) {
    const [p, c] = await Promise.all([api("me", key), api("cart", key)]);
    setProfile(p);
    setCart(c);
    if (p.city === "Bengaluru") {
      const menu = await api("restaurants/R001/menu?diet=" + p.diet, key);
      setFeatured(
        menu.dishes.filter(
          (d) =>
            ["D0001", "D0005", "D0006"].includes(d.id) &&
            !d.allergens.some((a) => p.allergens.includes(a)),
        ),
      );
    }
  }
  useEffect(() => {
    fetch("/genie/mode")
      .then((r) => r.json())
      .then((x) => setMode(x.mode))
      .catch(() => setMode("Offline"));
    const key = sessionStorage.getItem("twiggy");
    if (key) {
      token.current = key;
      sync(key).catch((e) => setError(e.message));
    }
  }, []);
  useEffect(() => {
    if (items.length) bottom.current?.scrollIntoView({ block: "end" });
  }, [items, busy]);
  useEffect(() => {
    if (!tracking) return;
    const controller = new AbortController();
    async function watch() {
      const response = await fetch("/genie/orders/" + tracking + "/events", {
        headers: { Authorization: "Bearer " + token.current },
        signal: controller.signal,
      });
      if (!response.ok) throw Error();
      const reader = response.body
        .pipeThrough(new TextDecoderStream())
        .getReader();
      let buffer = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) throw Error();
        buffer += value;
        const frames = buffer.split(/\r?\n\r?\n/);
        buffer = frames.pop();
        for (const frame of frames) {
          if (!frame.startsWith("data: ")) continue;
          const { status } = JSON.parse(frame.slice(6));
          setItems((rows) =>
            rows.map((row) =>
              row.order?.id === tracking &&
              !["CANCELLED", "DELIVERED"].includes(row.order.status)
                ? { ...row, order: { ...row.order, status } }
                : row,
            ),
          );
          if (["CANCELLED", "DELIVERED"].includes(status)) {
            setTracking(null);
            return;
          }
        }
      }
    }
    watch().catch(() => {
      if (!controller.signal.aborted) {
        setTracking(null);
        setError("Live updates stopped. Use Track order to refresh.");
      }
    });
    return () => controller.abort();
  }, [tracking]);
  async function account(data) {
    try {
      const path = data ? "auth/login" : "eval/token";
      const { token: key } = await api(path, null, POST(data || demo));
      sessionStorage.setItem("twiggy", key);
      location.reload();
    } catch (e) {
      setError(e.message);
    }
  }
  async function send(value) {
    const message = value.trim();
    if (!message || sending.current) return;
    sending.current = true;
    setBusy(true);
    setError("");
    setText("");
    setPending(null);
    setItems((old) => [...old, { type: "user", text: message }]);
    try {
      if (!token.current) {
        const { token: key } = await api("eval/token", null, POST(demo));
        token.current = key;
        sessionStorage.setItem("twiggy", key);
        await sync(key);
      }
      const body = POST({ text: message, challenge: pending?.challenge });
      body.headers.Authorization = "Bearer " + token.current;
      const r = await fetch("/genie/chat", body);
      if (!r.ok)
        throw Error(
          r.status === 401
            ? "Session expired. Sign in again."
            : "Chat unavailable. Check the Genie server.",
        );
      const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += value;
        const fragments = buffer.split("\n");
        buffer = fragments.pop();
        for (const line of fragments) {
          if (!line) continue;
          const e = JSON.parse(line);
          if (e.type === "model" || e.type === "usage") continue;
          if (e.type === "waiting") {
            setTrace((t) =>
              [
                {
                  name: "Groq",
                  status: "retry in " + Math.ceil(e.seconds) + "s",
                },
                ...t,
              ].slice(0, 12),
            );
            continue;
          }
          if (e.type === "tool") {
            setTrace((t) =>
              [e, ...(e.status === "running" ? t : t.slice(1))].slice(0, 12),
            );
            continue;
          }
          if (e.type === "cart") {
            setCart(e.cart);
            continue;
          }
          if (e.type === "preview") setPending(e);
          if (e.type === "order")
            setTracking(
              ["DELIVERED", "CANCELLED"].includes(e.order.status)
                ? null
                : e.order.id,
            );
          setItems((t) =>
            e.type === "text" && t.at(-1)?.type === "text"
              ? [...t.slice(0, -1), { ...e, text: t.at(-1).text + e.text }]
              : [...t, e],
          );
        }
      }
      setCart(await api("cart", token.current));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
      sending.current = false;
    }
  }
  async function showOrders() {
    try {
      setOrders(token.current ? await api("orders", token.current) : []);
      history.current.showModal();
    } catch (e) {
      setError(e.message);
    }
  }
  return (
    <>
      <header>
        <div className="bar">
          <strong className="brand">
            <Genie size={42} />
            Twiggy <em>Genie</em>
          </strong>
          <span className="place">
            <MapPin />
            {profile.city}
          </span>
          <span className="space" />
          <button onClick={showOrders} disabled={busy}>
            <Clock3 />
            Orders
          </button>
          <button
            className="account"
            aria-label="Account"
            disabled={busy}
            onClick={() => {
              setError("");
              login.current.showModal();
            }}
          >
            <UserRound />
          </button>
          <a className="mobile" href="#cart">
            <ShoppingBag />
            {cart.items.length}
          </a>
        </div>
      </header>
      <main>
        <section id="chat" className="chat">
          <div className="top">
            <span className="dot" />
            {mode}
            <span className="space" />
            <Leaf />
            {profile.diet} · ₹{profile.default_budget || 500} budget
          </div>
          <div className="scroll">
            {!items.length ? (
              <div className="welcome">
                <Genie size={88} />
                <h1>
                  What are you <em>craving?</em>
                </h1>
                <p>
                  {mode === "Local demo"
                    ? "Search by dish or restaurant, or try a pick below."
                    : "Tell me what sounds good and I’ll help you order."}
                </p>
                {featured.length > 0 ? (
                  <>
                    <div className="label">From Chaat Hub 1</div>
                    <div className="picks">
                      {featured.map((d) => (
                        <button key={d.id} onClick={() => send("add " + d.id)}>
                          <Dish
                            kind={["D0001", "D0005", "D0006"].indexOf(d.id)}
                          />
                          <b>{d.name}</b>
                          <span>
                            ₹{d.price} · {d.eta_minutes} min <Plus />
                          </span>
                        </button>
                      ))}
                    </div>
                  </>
                ) : (
                  <div className="picks">
                    {["Dosa", "Idli", "Vada"].map((name, index) => (
                      <button key={name} onClick={() => send("Find " + name)}>
                        <Dish kind={index} />
                        <b>
                          {name}
                          <ChevronRight />
                        </b>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              items.map((e, i) => (
                <div key={i} className={"message " + e.type}>
                  {e.type === "results" ? (
                    <Results event={e} send={send} busy={busy} />
                  ) : e.type === "preview" ? (
                    <section className="receipt">
                      <strong>
                        {e.second ? "Second confirmation" : "Review your order"}
                      </strong>
                      <Lines cart={e.cart} />
                      <p>
                        Deliver to {e.address} · {e.cart.delivery.eta_minutes}{" "}
                        min
                      </p>
                      <b>Total ₹{e.cart.total}</b>
                      <small>
                        Valid until {new Date(e.expires).toLocaleTimeString()}
                      </small>
                    </section>
                  ) : e.type === "order" ? (
                    <section className="receipt">
                      <strong>
                        Order #{e.order.id.slice(0, 8)} · ₹{e.order.total}
                      </strong>
                      <p aria-live="polite">
                        {e.order.status.replaceAll("_", " ")}
                      </p>
                      {i >= items.length - 2 && (
                        <>
                          <button
                            className="chip"
                            disabled={busy}
                            onClick={() => send("track order")}
                          >
                            Track order
                          </button>
                          {["PLACED", "ACCEPTED"].includes(e.order.status) && (
                            <button
                              className="chip"
                              disabled={busy}
                              onClick={() => send("cancel order")}
                            >
                              Cancel order
                            </button>
                          )}
                        </>
                      )}
                    </section>
                  ) : (
                    <span>
                      {e.type === "text" && <Genie size={34} />}
                      {e.text}
                    </span>
                  )}
                </div>
              ))
            )}
            {busy && <small>Genie is working…</small>}
            {pending && !busy && (
              <div className="answers">
                <button className="primary" onClick={() => send("yes")}>
                  Yes, {pending.second ? "confirm" : "place order"} · ₹
                  {pending.cart.total}
                </button>
                <button className="chip" onClick={() => send("no")}>
                  No, stop
                </button>
              </div>
            )}
            <div ref={bottom} />
          </div>
          <div className="compose">
            {error && <p role="alert">{error}</p>}
            <div className="quick">
              <button
                className="chip"
                disabled={busy}
                onClick={() => send("browse restaurants")}
              >
                <Utensils />
                Restaurants
              </button>
              {profile.city === "Bengaluru" && (
                <button
                  className="chip"
                  disabled={busy}
                  onClick={() => send("menu R001")}
                >
                  Chaat Hub menu
                </button>
              )}
              <button
                className="chip"
                disabled={busy}
                onClick={() => send("view cart")}
              >
                View cart
              </button>
              <button
                className="chip"
                disabled={busy}
                onClick={() => send("my usual")}
              >
                My usual
              </button>
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                send(text);
              }}
            >
              <input
                aria-label="Message Genie"
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder={
                  mode === "Local demo"
                    ? "Try “dosa” or “make it two”"
                    : "Ask Genie for a dish or a restaurant…"
                }
                maxLength={600}
              />
              <button aria-label="Send" disabled={busy || !text.trim()}>
                <ArrowUp />
              </button>
            </form>
            <small>
              Simulated orders only · No payments or real deliveries
            </small>
          </div>
        </section>
        <aside>
          <section id="cart">
            <h2>
              <ShoppingBag />
              Your cart
              <span className="count">
                {cart.items.reduce((s, x) => s + x.quantity, 0)}
              </span>
            </h2>
            {cart.items.length ? (
              <>
                <Lines cart={cart} send={send} busy={busy} />
                <div className="line">
                  <span>Estimated time</span>
                  <b>{cart.delivery?.eta_minutes || "—"} min</b>
                </div>
              </>
            ) : (
              <div className="empty">
                <ShoppingBag />
                <b>Your cart is empty</b>
                <small>Add a dish to get started.</small>
              </div>
            )}
            <div className="line total">
              Total<strong>₹{cart.total}</strong>
            </div>
            {cart.over_budget && (
              <p className="warning">
                Above your ₹{profile.default_budget} budget
              </p>
            )}
            <button
              disabled={!cart.items.length || busy}
              className="primary wide"
              onClick={() => {
                send("checkout");
                location.hash = "chat";
              }}
            >
              Review order <ArrowRight />
            </button>
          </section>
          <section className="trace">
            <h2>
              <Activity />
              Tool activity
            </h2>
            {!trace.length ? (
              <p>MCP calls will appear here as you chat.</p>
            ) : (
              trace.map((a, i) => (
                <div key={i} className={a.status}>
                  <code>{a.name}</code>
                  <small>
                    {a.status === "done" && <Check />}
                    {a.status}
                  </small>
                </div>
              ))
            )}
          </section>
        </aside>
      </main>
      <dialog ref={login}>
        <h2>Account</h2>
        <p>
          {profile.email || "Demo profile"} · {profile.city} · {profile.diet}
        </p>
        <p>Avoiding {profile.allergens.join(", ") || "no listed allergens"}</p>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            account(Object.fromEntries(new FormData(e.currentTarget)));
          }}
        >
          <input name="email" type="email" placeholder="Email" required />
          <input
            name="password"
            type="password"
            placeholder="Password"
            required
          />
          <button className="primary">Sign in</button>
        </form>
        {error && <p role="alert">{error}</p>}
        <button className="link" onClick={() => account(null)}>
          New demo account
        </button>
        <button
          className="link"
          onClick={() => {
            sessionStorage.removeItem("twiggy");
            location.reload();
          }}
        >
          Sign out
        </button>
        <button className="chip" onClick={() => login.current.close()}>
          Close
        </button>
      </dialog>
      <dialog ref={history}>
        <h2>Order history</h2>
        {orders.length ? (
          orders.map((o) => (
            <div className="line" key={o.id}>
              #{o.id.slice(0, 8)} · {o.status} · ₹{o.total}
            </div>
          ))
        ) : (
          <p>No orders yet.</p>
        )}
        <button className="chip" onClick={() => history.current.close()}>
          Close
        </button>
      </dialog>
    </>
  );
}
