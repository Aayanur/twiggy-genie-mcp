import "./style.css";
export const metadata = {
  title: "Twiggy Genie · Order food",
  description: "Discover food and place a simulated order with Genie.",
};
export default function Layout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
