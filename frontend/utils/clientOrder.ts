// Liste « Tous » du CRM : les clients qui ont une soumission d'abord, de la plus
// récente à la plus vieille ; les simples contacts ensuite, par ordre alphabétique.
// Sans cela, une soumission faite à l'instant se perd parmi des centaines de contacts.
type Listed = { name: string; submissions: unknown[]; last_submission_date?: string | null };

const instant = (value?: string | null): number => {
  const time = value ? new Date(value).getTime() : NaN;
  return Number.isFinite(time) ? time : 0;
};

export const byRecentSubmission = <T extends Listed>(clients: T[]): T[] => {
  const withQuote = clients.filter((c) => c.submissions.length > 0);
  const contacts = clients.filter((c) => c.submissions.length === 0);
  withQuote.sort((a, b) => instant(b.last_submission_date) - instant(a.last_submission_date) || (a.name || '').localeCompare(b.name || ''));
  contacts.sort((a, b) => (a.name || '').localeCompare(b.name || ''));
  return [...withQuote, ...contacts];
};
