# SKY130A met3 via-to-via islands can be smaller than the m3.6 limit after
# streamout. Add metal only to the affected isolated connections; never move
# a via, remove metal, or join two met3 components. Units: 1 nm per DBU.
module Sky130Met3
  MIN_AREA = 240_000
  MIN_SPACE = 300
  WIDE_SPACE = 400
  HALF_WIDE_WIDTH = 1_500  # m3.3cd applies to 3 um-wide metal
  GRID = 5
  HOP_WIDTH = 330
  # m3.6 flags areas <= MIN_AREA, so advance to the next grid point.
  HOP_LENGTH = (MIN_AREA / (HOP_WIDTH * GRID) + 1) * GRID

  def self.repair(layout, top)
    layer = layout.find_layer(70, 20)
    return 0 if layer.nil?
    raise 'SKY130 met3 repair requires 0.001 um DBU' unless layout.dbu == 0.001

    metal = region(layout, top, 70, 20).merged
    wide_metal = metal.sized(-HALF_WIDE_WIDTH).sized(HALF_WIDE_WIDTH)
                     .snapped(GRID, GRID) & metal
    vias = [region(layout, top, 69, 44), region(layout, top, 70, 44)]
    die_bounds = top.bbox
    patches = RBA::Region.new
    metal.each do |island|
      next if island.area > MIN_AREA

      box = island.bbox
      next unless box.width >= HOP_WIDTH && island.holes == 0
      source = RBA::Region.new(island)
      landings = vias.map { |cuts| cuts.interacting(source) }
      next unless landings.all? { |cuts| cuts.count == 1 }

      # Anchor the strip to the cuts, rather than to the island's bbox:
      # a landing can have a short perpendicular spur.
      a, b = landings.map(&:bbox).sort_by(&:left)
      y = a.center.y
      next unless b.center.y == y && a.right < b.left
      bottom = y - HOP_WIDTH / 2
      upper = bottom + HOP_WIDTH
      next unless bottom >= box.bottom && upper <= box.top && bottom % GRID == 0
      next unless ((landings[0] + landings[1]) - source).is_empty?

      extension = HOP_LENGTH - box.width
      raise "Unexpected met3 hop bounds #{box}" unless extension > 0 && extension % GRID == 0
      window = RBA::Region.new(box.enlarged(extension + WIDE_SPACE))
      others = (metal.interacting(window) - source) + patches.interacting(window)
      wide_neighbors = wide_metal.interacting(window)
      foreign_cuts = (vias[0].interacting(window) - landings[0]) +
                     (vias[1].interacting(window) - landings[1])

      # Prefer a single-ended extension, then try splitting it across ends.
      offsets = [0, extension] + (GRID...extension).step(GRID).to_a
      chosen = offsets.find do |left|
        candidate = RBA::Box.new(box.left - left, bottom,
                                 box.right + extension - left, upper)
        next false unless die_bounds.contains?(candidate.p1) && die_bounds.contains?(candidate.p2)
        added = RBA::Region.new(candidate) - source
        next false unless added.interacting(others).is_empty? &&
                          added.separation_check(others, MIN_SPACE).is_empty?
        next false unless added.separation_check(wide_neighbors, WIDE_SPACE).is_empty?
        next false unless added.interacting(foreign_cuts).is_empty?

        patches.insert(candidate)
        true
      end
      raise "No safe met3 area extension at #{box}" if chosen.nil?
    end

    shapes = top.shapes(layer)
    patches.each { |patch| shapes.insert(patch) }
    patches.count
  end

  def self.region(layout, top, layer, datatype)
    index = layout.find_layer(layer, datatype)
    index.nil? ? RBA::Region.new : RBA::Region.new(top.begin_shapes_rec(index))
  end
  private_class_method :region
end
