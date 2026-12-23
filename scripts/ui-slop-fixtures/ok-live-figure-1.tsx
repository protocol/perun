export const X = ({ n, when }: { n: number; when: string }) => (
  <aside>
    <p>{n} online now</p>
    <p>Last updated {when}</p>
    <p>Online now</p>
    <p>{`${n} viewing`}</p>
  </aside>
);
