def parse_item(raw)
  name, count, unit = raw.split("|")
  return nil if name.nil? || name.empty?
  total = count.to_i
  low = total < 10
  { name: name.strip, count: total, low: low, unit: unit == "B" ? "box" : "each" }
end
