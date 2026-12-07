// Placeholder for features that are designed but not built yet.
import { Link } from "react-router-dom";

export default function ComingSoon({ title, feature, description }) {
  return (
    <div className="mx-auto flex max-w-xl flex-col items-center gap-3 rounded-xl border border-dashed border-line bg-white px-8 py-14 text-center">
      <p className="text-xs font-semibold text-brand">{feature}</p>
      <h1 className="text-2xl font-bold text-ink">{title}</h1>
      <p className="text-sm text-muted">{description}</p>
      <Link to="/discover" className="mt-2 text-sm font-semibold text-brand">Back to Discover</Link>
    </div>
  );
}
