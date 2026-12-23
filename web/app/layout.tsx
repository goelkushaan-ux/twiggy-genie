import "./globals.css";

export const metadata = { title: "Twiggy Genie" };

export default function Layout({ children }: { children: React.ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}
