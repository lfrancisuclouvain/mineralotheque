// Masque du sujet d'une photo (détourage de macOS, framework Vision, sur le Mac, sans réseau).
// detourer <image> <masque.png> : écrit un masque en niveaux de gris (blanc = sujet) de la taille de l'image.
// Code de sortie 2 : aucun sujet trouvé.
import Foundation
import Vision
import CoreImage

let args = CommandLine.arguments
guard args.count == 3 else { FileHandle.standardError.write("usage : detourer <image> <masque.png>\n".data(using: .utf8)!); exit(1) }
let handler = VNImageRequestHandler(url: URL(fileURLWithPath: args[1]))
let requete = VNGenerateForegroundInstanceMaskRequest()
do {
    try handler.perform([requete])
    guard let obs = requete.results?.first, !obs.allInstances.isEmpty else { print("aucun sujet"); exit(2) }
    let masque = try obs.generateScaledMaskForImage(forInstances: obs.allInstances, from: handler)
    let ci = CIImage(cvPixelBuffer: masque)
    try CIContext().writePNGRepresentation(of: ci, to: URL(fileURLWithPath: args[2]), format: .L8,
                                           colorSpace: CGColorSpaceCreateDeviceGray())
    print("\(obs.allInstances.count) sujet(s)")
} catch {
    FileHandle.standardError.write("\(error)\n".data(using: .utf8)!)
    exit(1)
}
