// Liste unique du CRM (2 déc. 2026) : contacts d'évaluation et clients de soumission au
// même endroit. Ceux qui ont une soumission ou une évaluation d'abord, de l'activité la
// plus récente à la plus vieille ; les simples contacts ensuite, par ordre alphabétique.
type Listed = {
  name: string;
  submissions: unknown[];
  last_submission_date?: string | null;
  dossier?: { createdAt?: string } | null;
};

const instant = (value?: string | null): number => {
  const time = value ? new Date(value).getTime() : NaN;
  return Number.isFinite(time) ? time : 0;
};

// Date de la dernière soumission ou de l'évaluation, la plus récente des deux.
// La date d'un simple contact (son import) ne compte pas.
const lastActivity = (c: Listed): number =>
  Math.max(c.submissions.length > 0 ? instant(c.last_submission_date) : 0, c.dossier ? instant(c.dossier.createdAt) : 0);

const isActive = (c: Listed): boolean => c.submissions.length > 0 || !!c.dossier;
const byName = (a: Listed, b: Listed): number => (a.name || '').localeCompare(b.name || '');

export const byRecentActivity = <T extends Listed>(clients: T[]): T[] => {
  const active = clients.filter(isActive).sort((a, b) => lastActivity(b) - lastActivity(a) || byName(a, b));
  const contacts = clients.filter((c) => !isActive(c)).sort(byName);
  return [...active, ...contacts];
};
