import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { Navigate, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { api, ApiError } from "@/lib/api";
import { rememberJoin } from "@/lib/growth";
import { useAuth } from "@/stores/auth";

/** A teacher's one link for a whole batch (/join/CODE). Signed in: join now. Not yet: keep the code, sign up first,
    and the app joins the class right after (AppShell). */
export default function JoinClass() {
  const { code = "" } = useParams();
  const token = useAuth((s) => s.token);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const once = useRef(false);
  useEffect(() => {
    if (!token || once.current) return;
    once.current = true;
    api.joinClass(code)
      .then((c) => {
        toast.success(`You joined ${c.name}. ${c.teacher} can now see your progress (never your notes or doubts).`);
        void qc.invalidateQueries({ queryKey: ["classes"] });  // the list shows the new class, even if it was open a moment ago
        navigate("/app/classes", { replace: true });
      })
      .catch((e) => { toast.error(e instanceof ApiError ? e.message : "Couldn't join that class."); navigate("/app/classes", { replace: true }); });
  }, [token, code, navigate, qc]);
  if (!token) {
    rememberJoin(code);
    return <Navigate to="/signup" replace />;
  }
  return <div className="grid min-h-dvh place-items-center text-sm text-muted">Joining the class…</div>;
}
