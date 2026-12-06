const demoPhoto = /^\/demo\/vehicles\/[a-z0-9-]+\.jpg$/;

export function imageSrc(value: string | null) {
  if (!value) return null;
  const url = URL.parse(value);
  if (url?.origin === 'https://assets.example.test' && demoPhoto.test(url.pathname)) {
    return import.meta.env.BASE_URL + url.pathname.slice(1);
  }
  return url?.protocol === 'https:' && !url.username && !url.password ? url.href : null;
}
