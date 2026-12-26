import { PointerEvent, ReactNode, useEffect, useRef, useState } from "react";

/** A button with a panel over the page. A click elsewhere or Escape closes it.
 *  hover: the mouse over the button opens it too, and a click then keeps it open. */
export function PopOut({ label, className = "", link, hover, children }:
  { label: string; className?: string; link?: boolean; hover?: boolean; children: ReactNode }) {
  const [open, setOpen] = useState<"" | "hover" | "click">("");
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    // composedPath: a button that was clicked may already be gone from the page
    const click = (e: Event) => { if (box.current && !e.composedPath().includes(box.current)) setOpen(""); };
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (box.current?.contains(document.activeElement)) button.current?.focus();
      setOpen("");
    };
    document.addEventListener("click", click);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("click", click);
      document.removeEventListener("keydown", key);
    };
  }, [open]);
  const over = (on: boolean) => (e: PointerEvent) => {
    if (hover && e.pointerType === "mouse") setOpen((o) => (o === "click" ? o : on ? "hover" : ""));
  };
  return (
    <div className={`popout ${className}`} ref={box}>
      <button ref={button} className={link ? "link small" : "btn"} aria-expanded={Boolean(open)}
        onClick={() => setOpen((o) => (o === "click" ? "" : "click"))}
        onPointerEnter={over(true)} onPointerLeave={over(false)}>
        {label}{!link && <span className="muted">▾</span>}
      </button>
      {open && <div className="popout-panel">{children}</div>}
    </div>
  );
}
