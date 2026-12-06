import Foundation

@main struct BundleTests {
    static func main() throws {
        let mesh=ScanMesh(vertices:[SIMD3<Float>(0,0,0),SIMD3<Float>(100,0,0),SIMD3<Float>(0,50,0)],
                          normals:[],faces:[Triangle(a:0,b:1,c:2,classification:0)])
        let feature=ScanFeature(id:UUID(),label:"Клипса",kind:"Отверстие",measuredMM:8.3,notes:"штангенциркуль",
                                pointApproxMM:[10,0,0],photo:nil,photoPixels:nil,cameraImageResolution:nil,
                                cameraIntrinsicsColumns:nil,cameraToWorldColumnsMeters:nil,highResolutionCapture:nil)
        let scan=PassoCapture(mesh:mesh,originMM:[10,20,30],part:"Передний бампер",mode:"detail",frames:4,
                              skippedMotionFrames:3,cameraHeightRangeCM:[-15,25],features:[feature],photos:[])
        let url=try PassoBundle.write(scan,features:[feature],fullPhotos:false)
        let bytes=try Data(contentsOf:url)
        precondition(Array(bytes.prefix(4)) == [0x50,0x4b,0x03,0x04])
        precondition(bytes.range(of:Data("surface.ply".utf8)) != nil)
        precondition(bytes.range(of:Data("measurements.json".utf8)) != nil)
        precondition(bytes.range(of:Data("8.3".utf8)) != nil)
        precondition(PassoBundle.ply(mesh).suffix(14).first == 3)
        print(url.path)
    }
}
