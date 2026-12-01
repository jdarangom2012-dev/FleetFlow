/** Pantallas donde se escribe: no se recrean al sincronizar, para no borrar lo que la persona lleva escrito. */
const TYPING_TABS = new Set<string>(["new-expense", "new-incident", "inspection", "service", "voice", "scan"]);

export function screenKey(tab: string, tick: number, serviceId: string | null): string {
  if (tab === "service") return `service-${serviceId}`;
  return TYPING_TABS.has(tab) ? tab : `${tab}-${tick}`;
}
