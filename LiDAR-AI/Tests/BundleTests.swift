import Foundation

@main struct BundleTests {
    static func main() throws {
        precondition(MeshProcessor.visibleDepth(saved:0.54,live:0.52))
        precondition(!MeshProcessor.visibleDepth(saved:0.54,live:0.29))
        precondition(!MeshProcessor.visibleDepth(saved:0.54,live:.nan))
        precondition(!MeshProcessor.visibleDepth(saved:0.54,live:0))

        var depth=Array(repeating:Float(1.2),count:20*20)
        for y in 7...13 {for x in 7...13 {depth[y*20+x]=0.45}}
        let region=MeshProcessor.seedRegion(depth,width:20,height:20,x:10,y:10,depth:0.45)
        precondition(region.count==49 && region.allSatisfy{depth[$0]==0.45})
        let connected=ScanMesh(vertices:[SIMD3<Float>(0,0,0),SIMD3<Float>(1,0,0),SIMD3<Float>(1,1,0),SIMD3<Float>(0,1,0),
                                                     SIMD3<Float>(7,0,0),SIMD3<Float>(8,0,0),SIMD3<Float>(8,1,0)],
            normals:[],faces:[Triangle(a:0,b:1,c:2,classification:0),Triangle(a:0,b:2,c:3,classification:0),Triangle(a:4,b:5,c:6,classification:0)])
        precondition(MeshProcessor.trim(connected,fractions:[0,0,0,0,0,0],noise:2).faces.count==2)
        precondition(MeshProcessor.trim(connected,fractions:[0,0.2,0,0,0,0],noise:0).faces.count==2)
        precondition(connected.faces.count==3)
        let crop=TabletopCrop(surface:SIMD3<Float>(0,0.10,0.6),forward:SIMD3<Float>(0,0,1),
                              tableY:0,width:0.123,depth:0.099,height:0.199)
        precondition(crop.contains(SIMD3(0.06,0.20,0.65)))
        precondition(!crop.contains(SIMD3(0,0.001,0.63)))
        precondition(!crop.contains(SIMD3(0.4,0.14,0.64)))
        precondition(!crop.contains(SIMD3(0,0.14,0.9)))
        precondition(!crop.contains(SIMD3(0,0.4,0.65)))
        let rotated=TabletopCrop(surface:SIMD3<Float>(0,0.10,0),forward:SIMD3<Float>(1,0,1),
                                 tableY:0,width:0.123,depth:0.099,height:0.199)
        precondition(rotated.contains(rotated.center) && rotated.bounds.contains(rotated.center))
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
