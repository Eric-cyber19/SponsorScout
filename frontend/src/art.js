// 3D pictures: Fluent Emoji by Microsoft, MIT license (img/LICENSE).
const files = import.meta.glob("./img/*.webp", { eager: true, import: "default" });
export const img = (name) => files[`./img/${name}.webp`];

const TINTS = ["coral", "sun", "sky", "mint", "pink"];
export const tint = (text) => TINTS[[...text].reduce((n, c) => (n * 31 + c.codePointAt(0)) >>> 0, 7) % TINTS.length];

const pick = (list, text) => list.find(([words]) => new RegExp(`\\b(${words})`, "i").test(text))?.[1];
const EVENTS = [
  ["golf", "flag_in_hole"], ["\\d+ ?k\\b|run|race|marathon|walk", "running_shoe"], ["play\\b|theat|drama|musical|show", "performing_arts"],
  ["hack|tech|coding|robot", "laptop"], ["concert|band|music|choir|dance", "musical_notes"], ["soccer|football", "soccer_ball"],
  ["basketball|hoops", "basketball"], ["bik|cycl|ride", "bicycle"], ["art|paint|craft", "artist_palette"], ["graduat|school|class|college", "graduation_cap"],
  ["food drive|pantry|meal", "canned_food"], ["book|read|library", "books"], ["pet|dog|animal|shelter", "paw_prints"], ["trip|travel|conference", "airplane"],
  ["garden|green|earth|clean", "seedling"], ["gala|auction|raffle", "wrapped_gift"], ["charity|benefit|fundrais", "red_heart"],
  ["tournament|cup\\b|game", "trophy"], ["party|fest|formal|birthday", "party_popper"],
];
const BUSINESSES = [
  ["pizz", "pizza"], ["coffee|cafe|café|brew|tea\\b|espresso", "hot_beverage"], ["bank|credit union|insurance|financ", "bank"], ["bike|cycl", "bicycle"],
  ["bowl|salad|juice|smoothie", "green_salad"], ["donut|doughnut|baker|bagel", "doughnut"], ["sport|running|shoe|athletic|fitness|gym", "running_shoe"],
  ["book", "books"], ["golf", "flag_in_hole"], ["pet|vet\\b|animal", "paw_prints"], ["market|grocer|foods", "shopping_bags"],
];
export const eventArt = (name) => img(pick(EVENTS, name) || "admission_tickets");
export const businessArt = (name) => { const found = pick(BUSINESSES, name); return found && img(found); };
