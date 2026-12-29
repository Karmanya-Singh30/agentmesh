const box = document.querySelector("#entries");
const add = (tag, text, parent = box) => {
  const node = document.createElement(tag);
  node.textContent = text;
  parent.append(node);
  return node;
};

try {
  const registry = await (await fetch("known-errors.json")).json();
  box.replaceChildren();
  for (const entry of registry.entries) {
    add("h2", entry.summary);
    for (const fix of entry.fixes) add("p", fix.text).className = "fix";
    for (const source of entry.sources) {
      // only an https address becomes a link; anything else stays text
      if (/^https:\/\//.test(source.url)) add("a", source.url, add("p", "Source: ")).href = source.url;
      else add("p", `Source: ${source.url}`);
    }
    const also = Object.entries(entry.applies_when.dependencies ?? {}).map(([name, range]) => ` with ${name} ${range}`).join("");
    add("p", `Applies to ${registry.package} ${entry.applies_when.package_version}${also}.`).className = "applies";
  }
} catch {
  box.textContent = "Could not load known-errors.json.";
}
