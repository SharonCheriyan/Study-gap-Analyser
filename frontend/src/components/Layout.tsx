import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

const navItems = [
  { to: "/", label: "Dashboard" },
  { to: "/documents", label: "Study Materials" },
  { to: "/graph", label: "Knowledge Graph" },
  { to: "/questions", label: "Question Bank" },
  { to: "/assessments", label: "Diagnostic Assessments" },
  { to: "/root-cause", label: "Root-Cause Analysis" },
  { to: "/roadmap", label: "Learning Roadmap" },
  { to: "/profile", label: "Student Profile" },
];

export function Layout() {
  const { profile, logout } = useAuth();
  const navigate = useNavigate();
  const [mobileOpen, setMobileOpen] = useState(false);

  const handleLogout = async () => {
    await logout();
    navigate("/login");
  };

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col md:flex-row">
      {/* Sidebar */}
      <aside className="bg-academic-900 text-white md:w-64 flex-shrink-0">
        <div className="flex items-center justify-between px-5 py-4 border-b border-academic-800">
          <div>
            <span className="text-lg font-bold tracking-tight">StudyGap AI</span>
            <p className="text-xs text-slate-300">Diagnostic Gap Analyzer</p>
          </div>
          <button
            type="button"
            className="md:hidden rounded-md px-2 py-1 text-xs border border-slate-600"
            onClick={() => setMobileOpen((prev) => !prev)}
            aria-label="Toggle navigation"
          >
            {mobileOpen ? "Close" : "Menu"}
          </button>
        </div>

        <nav className={`${mobileOpen ? "block" : "hidden"} md:block px-3 py-4 space-y-1`}>
          {navItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/"}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `block rounded-lg px-3 py-2 text-sm font-medium transition ${
                  isActive
                    ? "bg-academic-600 text-white"
                    : "text-slate-200 hover:bg-academic-800 hover:text-white"
                }`
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="bg-white border-b border-slate-200 px-6 py-3.5 flex items-center justify-between">
          <div>
            <p className="text-sm font-semibold text-slate-900">
              {profile?.full_name ?? "Student"}
            </p>
            <p className="text-xs text-slate-500">
              {profile?.university || profile?.degree_program || profile?.email}
            </p>
          </div>
          <button
            type="button"
            onClick={handleLogout}
            className="rounded-lg border border-slate-300 px-3.5 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-100 transition"
          >
            Sign out
          </button>
        </header>

        <main className="flex-1 p-6 max-w-6xl w-full mx-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
