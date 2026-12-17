import { AuthForm } from "@/components/AuthForm";
import { signupAllowed } from "../signup-allowed";

export const dynamic = "force-dynamic";

export default async function SignInPage() {
  return <AuthForm mode="sign-in" signupAllowed={await signupAllowed()} />;
}
