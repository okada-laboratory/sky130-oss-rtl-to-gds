# klayout -zz -rd input=raw.gds -rd output=repaired.gds -rd top=TOP -rm repair_gds.rb
require 'tempfile'
require_relative 'repair_met3'

unless [$input, $output, $top].all? { |value| value && !value.empty? }
  raise 'Specify input, output, and top with -rd'
end
input = File.expand_path($input)
output = File.expand_path($output)
raise 'Output must be a new GDS file' if File.exist?(output) || File.symlink?(output)

layout = RBA::Layout.new
layout.read(input)
top = layout.top_cells.find { |cell| cell.name == $top }
raise "No top-level cell named #{$top}" unless top

count = Sky130Met3.repair(layout, top)
Tempfile.create(['.repair-met3-', '.gds'], File.dirname(output)) do |temp|
  layout.write(temp.path)
  raise 'KLayout produced an empty GDS' unless File.size?(temp.path)

  File.rename(temp.path, output)
end
puts "Extended #{count} undersized met3 connections"
