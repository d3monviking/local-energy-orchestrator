import RoleHeader from "@/components/layout/RoleHeader";

export default function DiscomLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="discom-shell min-h-screen flex flex-col">
      <RoleHeader
        title="DISCOM dashboard"
        nav={[
          { href: "/discom", label: "Overview" },
          { href: "/discom/actions", label: "Actions" },
          { href: "/discom/reliability", label: "Reliability" },
          { href: "/discom/flexibility", label: "Flexibility (DFPO)" },
          { href: "/discom/impact", label: "Impact & economics" },
        ]}
      />
      <div className="flex-1">{children}</div>
    </div>
  );
}
