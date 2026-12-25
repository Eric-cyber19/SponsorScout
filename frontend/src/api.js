export async function api(path, method = "GET", body) {
  let response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: { "Content-Type": "application/json", "X-SponsorScout": "1" },
      body: body && JSON.stringify(body),
    });
  } catch {
    throw new Error("SponsorScout isn't running. Start it again, then reload this page.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(explain(data.detail));
  return data;
}

function explain(detail) {
  if (Array.isArray(detail)) {
    return detail.map((d) => {
      const field = d.loc?.slice(1).join(" ").replaceAll("_", " ");
      return `${field ? `${field}: ` : ""}${d.msg.replace("Value error, ", "")}`;
    }).join(" ");
  }
  return detail || "Something went wrong. Try again.";
}
