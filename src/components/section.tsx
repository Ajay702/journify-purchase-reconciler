import type { ReactNode } from "react";

export function Section({ id, eyebrow, title, lead, children }: {
  id: string;
  eyebrow?: string;
  title: string;
  lead?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section id={id} className="border-t border-line py-14">
      <div className="mx-auto max-w-[1100px] px-8">
        {eyebrow && <p className="mb-2 text-sm text-ink-faint">{eyebrow}</p>}
        <h2 className="text-[26px] font-semibold leading-tight tracking-[-0.01em]">{title}</h2>
        {lead && <p className="mt-3 max-w-[760px] text-[15px] text-ink-soft">{lead}</p>}
        <div className="mt-8">{children}</div>
      </div>
    </section>
  );
}
