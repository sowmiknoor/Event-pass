// Shared building blocks styled after the Figma design.
import { createContext, useCallback, useContext, useState } from "react";
import { Icon, icons } from "./icons.jsx";

const BUTTON = {
  primary: "bg-brand text-white hover:bg-brand-hover disabled:bg-brand/50",
  secondary: "bg-white text-ink border border-line hover:bg-canvas disabled:text-muted",
  ghost: "text-muted hover:text-ink hover:bg-canvas",
  danger: "bg-white text-danger border border-line hover:bg-danger-soft",
};
const SIZE = { md: "px-[18px] py-[10px] text-sm", sm: "px-4 py-2 text-[13px]", xs: "px-3 py-1.5 text-xs" };

export function Button({ variant = "primary", size = "md", icon, className = "", children, ...props }) {
  return (
    <button
      type="button"
      className={`inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-[10px] font-semibold transition-colors disabled:cursor-not-allowed ${BUTTON[variant]} ${SIZE[size]} ${className}`}
      {...props}
    >
      {icon && <Icon src={icon} size={16} />}
      {children}
    </button>
  );
}

export function Pill({ tone = "brand", className = "", children }) {
  const tones = {
    brand: "bg-brand-soft text-brand",
    warning: "bg-warning-soft text-warning",
    success: "bg-success-soft text-success",
    danger: "bg-danger-soft text-danger",
    neutral: "bg-chip text-muted",
  };
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-semibold ${tones[tone]} ${className}`}>
      {children}
    </span>
  );
}

export function Card({ className = "", children }) {
  return <div className={`rounded-xl border border-line bg-white ${className}`}>{children}</div>;
}

export function SectionTitle({ title, subtitle, icon, right }) {
  return (
    <div className="flex items-center justify-between gap-4">
      <div className="flex items-center gap-2.5">
        {icon && (
          <span className="flex size-8 items-center justify-center rounded-lg bg-popular-soft">
            <Icon src={icon} size={16} />
          </span>
        )}
        <div className="flex flex-col gap-0.5">
          <h2 className="text-lg font-bold text-ink">{title}</h2>
          {subtitle && <p className="text-[13px] text-muted">{subtitle}</p>}
        </div>
      </div>
      {right}
    </div>
  );
}

/** Native <select> dressed as the Figma dropdown ("Day: All days" / "Sort: Best match"). */
export function Dropdown({ label, value, onChange, options }) {
  return (
    <label className="relative inline-flex items-center rounded-[10px] border border-line bg-white text-[13px] font-medium text-ink">
      <span className="pointer-events-none absolute left-3.5">{label}:</span>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="cursor-pointer appearance-none bg-transparent py-[9px] pr-9 font-medium focus:outline-none"
        style={{ paddingLeft: `${label.length * 7.5 + 22}px` }}
      >
        {options.map((o) => (
          <option key={o.value} value={o.value}>{o.label}</option>
        ))}
      </select>
      <Icon src={icons.chevron} size={14} className="pointer-events-none absolute right-3.5" />
    </label>
  );
}

export const inputCls =
  "w-full rounded-[10px] border border-line bg-white px-3 py-2 text-sm text-ink placeholder:text-muted focus:border-brand focus:outline-none";

export function Field({ label, hint, children }) {
  return (
    <label className="flex flex-col gap-1.5 text-[13px] font-medium text-ink">
      {label}
      {children}
      {hint && <span className="text-xs font-normal text-muted">{hint}</span>}
    </label>
  );
}

export function Modal({ onClose, children, width = "max-w-[720px]" }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/50 p-4" onMouseDown={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        className={`max-h-[92vh] w-full overflow-y-auto rounded-[14px] bg-white shadow-[0_24px_60px_rgba(0,0,0,0.25)] ${width}`}
        onMouseDown={(e) => e.stopPropagation()}
      >
        {children}
      </div>
    </div>
  );
}

export function CloseButton({ onClick }) {
  return (
    <button type="button" aria-label="Close" onClick={onClick}
      className="flex size-9 shrink-0 items-center justify-center rounded-[10px] bg-chip hover:bg-line">
      <Icon src={icons.close} size={18} />
    </button>
  );
}

export function Spinner({ label = "Loading…" }) {
  return <p className="py-16 text-center text-sm text-muted">{label}</p>;
}

export function ErrorBox({ children }) {
  return children ? <p className="rounded-[10px] bg-danger-soft px-3 py-2 text-sm text-danger">{children}</p> : null;
}

// ---------- toasts ----------
const ToastContext = createContext(() => {});

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const push = useCallback((text, tone = "success") => {
    const id = Math.random();
    setToasts((t) => [...t, { id, text, tone }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 3500);
  }, []);
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div className="fixed bottom-6 right-6 z-[60] flex flex-col gap-2">
        {toasts.map((t) => (
          <div key={t.id} className={`rounded-[10px] px-4 py-3 text-sm font-medium shadow-lg ${
            t.tone === "error" ? "bg-danger text-white" : t.tone === "warning" ? "bg-warning text-white" : "bg-ink text-white"}`}>
            {t.text}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export const useToast = () => useContext(ToastContext);
