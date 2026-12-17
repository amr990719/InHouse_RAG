import { redirect } from "next/navigation";

// Search models are managed on the Agents page.
export default function SearchModelPage() {
  redirect("/agents");
}
