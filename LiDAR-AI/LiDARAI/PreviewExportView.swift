import SwiftUI
import SceneKit
import UIKit

private struct ShareItem: Identifiable { let id=UUID(); let url: URL }
private struct ShareSheet: UIViewControllerRepresentable {
    let url:URL
    func makeUIViewController(context:Context)->UIActivityViewController {
        UIActivityViewController(activityItems:[url],applicationActivities:nil)
    }
    func updateUIViewController(_ uiViewController:UIActivityViewController,context:Context) {}
}
struct PreviewExportView: View {
    let source:PassoCapture
    let onBack:()->Void
    @State private var wire=false
    @State private var features:[ScanFeature]=[]
    @State private var scene=SCNScene()
    @State private var share:ShareItem?
    @State private var message=""
    @State private var working=false
    @State private var full=false
    @State private var measurements:[UUID:String]=[:]
    private let kinds=["Отверстие","Ширина паза","Между центрами","Контрольный размер","Другое"]
    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment:.leading,spacing:14) {
                    SceneView(scene:scene,pointOfView:nil,options:[.allowsCameraControl,.autoenablesDefaultLighting])
                        .frame(height:245).background(Color.black).clipShape(RoundedRectangle(cornerRadius:14))
                    Toggle("Рёбра сетки",isOn:$wire).onChange(of:wire) { value in
                        scene.rootNode.childNode(withName:"mesh",recursively:true)?.geometry?.firstMaterial?.fillMode=value ? .lines:.fill
                    }
                    Text("\(MeshProcessor.dimensions(source.mesh.bounds)) мм · \(source.mesh.faces.count) треугольников")
                        .font(.caption.monospacedDigit())
                    Text("Отверстия и крепления").font(.headline)
                    Text("Точки LiDAR приблизительные. Впиши размер с линейки или штангенциркуля, если он нужен для посадки детали.").font(.caption)
                    ForEach($features) { $feature in
                        VStack(alignment:.leading,spacing:8) {
                            TextField("Метка, например клипса слева",text:$feature.label)
                                .textFieldStyle(.roundedBorder)
                            Picker("Тип замера",selection:$feature.kind){ ForEach(kinds,id:\.self){Text($0)} }
                            TextField("Размер вручную, мм",text:Binding(get:{
                                measurements[feature.id] ?? ""
                            },set:{measurements[feature.id]=$0})).keyboardType(.decimalPad).textFieldStyle(.roundedBorder)
                            TextField("Примечание: где находится или какие точки замерены",text:$feature.notes)
                                .textFieldStyle(.roundedBorder)
                            if let photo=feature.photo, let data=source.photos.first(where:{$0.name==photo})?.compactJPEG,
                               let image=UIImage(data:data) {
                                Image(uiImage:image).resizable().scaledToFit().frame(maxHeight:155)
                            }
                        }.padding(10).background(.thinMaterial,in:RoundedRectangle(cornerRadius:10))
                    }
                    Button {
                        features.append(ScanFeature(id:UUID(),label:"Замер \(features.count+1)",kind:"Контрольный размер",
                            measuredMM:nil,notes:"",pointApproxMM:nil,photo:nil,photoPixels:nil,cameraImageResolution:nil,
                            cameraIntrinsicsColumns:nil,cameraToWorldColumnsMeters:nil,highResolutionCapture:nil))
                    } label: { Label("Добавить ручной замер",systemImage:"plus.circle") }.disabled(features.count>=24)
                    Toggle("Добавить фото в полном размере",isOn:$full)
                    Text(full ? "Один ZIP, но может быть больше 5 МБ. Отправь через веб-версию." : "Один ZIP до 5 МБ для отправки с iPhone. Сетка PLY сохраняется без упрощения при экспорте.")
                        .font(.caption).foregroundStyle(.secondary)
                    Button { export() } label:{
                        Label(working ? "Готовлю файл…" : "Сохранить и поделиться ZIP",systemImage:"square.and.arrow.up").frame(maxWidth:.infinity)
                    }.buttonStyle(.borderedProminent).disabled(working)
                    if !message.isEmpty { Text(message).font(.footnote) }
                }.padding()
            }.navigationTitle(source.part).navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement:.cancellationAction) { Button("Назад",action:onBack).disabled(working) } }
        }
        .onAppear{
            features=source.features
            measurements=Dictionary(uniqueKeysWithValues:source.features.compactMap { f in
                f.measuredMM.map { (f.id,String($0)) }
            })
        }
        .task {
            let mesh=source.mesh
            let preview=await Task.detached(priority:.userInitiated){ MeshProcessor.simplify(mesh,target:22000) }.value
            guard !Task.isCancelled else{return}
            scene=Self.makeScene(preview,wire:wire)
        }
        .sheet(item:$share){ShareSheet(url:$0.url)}
    }
    private static func mm(_ input:String)->Double? {
        let s=input.trimmingCharacters(in:.whitespacesAndNewlines).replacingOccurrences(of:",",with:".")
        guard let d=Double(s),d.isFinite,d>0,d<=100000 else{return nil}
        return d
    }
    private func export() {
        if measurements.values.contains(where:{ !$0.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty && Self.mm($0)==nil }) {
            message="Проверь ручные замеры: нужно положительное число в мм."
            return
        }
        working=true;message=""
        let scan=source, hi=full, items=features.map { item -> ScanFeature in
            var f=item
            if let input=measurements[f.id] {f.measuredMM=Self.mm(input)}
            return f
        }
        Task {
            let result=await Task.detached(priority:.userInitiated){Result{try PassoBundle.write(scan,features:items,fullPhotos:hi)}}.value
            working=false
            switch result {
            case .success(let url): share=ShareItem(url:url)
            case .failure(let e): message=e.localizedDescription
            }
        }
    }
    private static func makeScene(_ mesh:ScanMesh,wire:Bool)->SCNScene {
        let scene=SCNScene(); scene.background.contents=UIColor(white:0.06,alpha:1)
        guard let b=mesh.bounds,!mesh.faces.isEmpty else {return scene}
        let s=max(0.001,max(b.size.x,max(b.size.y,b.size.z)))
        let vertices=mesh.vertices.map { p -> SCNVector3 in let q=(p-b.center)/s; return SCNVector3(q.x,q.y,q.z) }
        let normals=mesh.normals.map{SCNVector3($0.x,$0.y,$0.z)}
        let ids=mesh.faces.flatMap{$0.indices.map{Int32($0)}}
        let element=SCNGeometryElement(indices:ids,primitiveType:.triangles)
        let geometry=SCNGeometry(sources:[SCNGeometrySource(vertices:vertices),SCNGeometrySource(normals:normals)],elements:[element])
        let material=SCNMaterial(); material.diffuse.contents=UIColor.systemTeal; material.isDoubleSided=true; material.fillMode=wire ? .lines:.fill; geometry.materials=[material]
        let node=SCNNode(geometry:geometry); node.name="mesh"; scene.rootNode.addChildNode(node)
        let camera=SCNNode(); camera.camera=SCNCamera(); camera.camera?.zNear=0.01; camera.camera?.zFar=100; camera.position=SCNVector3(1.5,1.1,1.8); camera.look(at:SCNVector3Zero); scene.rootNode.addChildNode(camera)
        return scene
    }
}
