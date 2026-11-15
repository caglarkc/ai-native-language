require 'ripper'
require 'json'
source = STDIN.read(1_048_577)
exit 2 if source.bytesize > 1_048_576
source.force_encoding(Encoding::UTF_8)
exit 2 unless source.valid_encoding?
tree = Ripper.sexp(source)
exit 2 if tree.nil?
result = JSON.generate(tree)
exit 2 if result.bytesize > 8_388_608
STDOUT.write(result)
