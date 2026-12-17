import { ClientProfileView } from "@/components/clients/ClientProfileView";

export default async function ClientDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <ClientProfileView clientId={id} />;
}
