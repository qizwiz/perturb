require_relative "parser"

r = parse_item("Pencil |42|B")
exit 1 unless r == { name: "Pencil", count: 42, low: false, unit: "box" }
