import './style.css';
import product from './product.json';
export const metadata = { title: product.title };
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}
